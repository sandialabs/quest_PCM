from pyomo.environ import *
from egret.model_library.unit_commitment.status_vars import _is_relaxed


class StorageConstraints:
    
    def __init__(self, pyomo_model):
        self.opt_model = pyomo_model

    def enforce_storage_constraints(self):
        self.enforce_mode_constraints()
        self.enforce_power_limits()
        self.enforce_startup_constraints()
        self.enforce_ramp_constraints()
        self.enforce_reserve_power_constraints()
        self.enforce_soc_constraints()
        self.enforce_energy_conservation()
        self.enforce_endpoint_soc_constraints()
        self.define_storage_costs()

    ###########################################################################
    # 1. Charge/discharge mode constraints
    ###########################################################################

    def enforce_mode_constraints(self):
        model = self.opt_model

        def charge_discharge_complementarity_rule(m, s, u, t):
            return (m.UnitChargeMode[s, u, t] + m.UnitDischargeMode[s, u, t] <= 1)

        model.StorageChargeDischargeComplementarity = Constraint(model.StorageUnits, model.TimePeriods, rule=charge_discharge_complementarity_rule)

    ###########################################################################
    # 2. Power limits
    ###########################################################################

    def enforce_power_limits(self):
        model = self.opt_model

        def min_charge_power_rule(m, s, u, t):
            return (m.PowerCharge[s, u, t] >= m.MinPowerCharge[s, u, t] * m.UnitChargeMode[s, u, t])
        
        model.StorageMinChargePower = Constraint(model.StorageUnits, model.TimePeriods, rule=min_charge_power_rule)

        def max_charge_power_rule(m, s, u, t):
            return (m.PowerCharge[s, u, t] <= m.MaxPowerCharge[s, u, t] * m.UnitChargeMode[s, u, t])
        
        model.StorageMaxChargePower = Constraint(model.StorageUnits, model.TimePeriods, rule=max_charge_power_rule)

        def min_discharge_power_rule(m, s, u, t):
            return (m.PowerDischarge[s, u, t] >= m.MinPowerDischarge[s, u, t] * m.UnitDischargeMode[s, u, t])

        model.StorageMinDischargePower = Constraint(model.StorageUnits, model.TimePeriods, rule=min_discharge_power_rule)

        def max_discharge_power_rule(m, s, u, t):
            return (m.PowerDischarge[s, u, t] <= m.MaxPowerDischarge[s, u, t] * m.UnitDischargeMode[s, u, t])

        model.StorageMaxDischargePower = Constraint(model.StorageUnits, model.TimePeriods, rule=max_discharge_power_rule)

    ###########################################################################
    # 3. Startup constraints
    ###########################################################################

    def enforce_startup_constraints(self):
        model = self.opt_model

        def charge_startup_rule(m, s, u, t):
            if t == m.InitialTime:
                return (m.UnitChargeStartup[s, u, t] >= m.UnitChargeMode[s, u, t] - m.InitialChargeMode[s, u])

            return (m.UnitChargeStartup[s, u, t] >= m.UnitChargeMode[s, u, t] - m.UnitChargeMode[s, u, t - 1])

        model.StorageChargeStartupConstraint = Constraint(model.StorageUnits, model.TimePeriods, rule=charge_startup_rule)

        def discharge_startup_rule(m, s, u, t):
            if t == m.InitialTime:
                return (m.UnitDischargeStartup[s, u, t] >= m.UnitDischargeMode[s, u, t] - m.InitialDischargeMode[s, u])

            return (m.UnitDischargeStartup[s, u, t] >= m.UnitDischargeMode[s, u, t] - m.UnitDischargeMode[s, u, t - 1])

        model.StorageDischargeStartupConstraint = Constraint(model.StorageUnits, model.TimePeriods, rule=discharge_startup_rule)

        def charge_discharge_startup_complementarity_rule(m, s, u, t):
            return (m.UnitChargeStartup[s, u, t] + m.UnitDischargeStartup[s, u, t] <= 1)

        model.StorageStartupComplementarity = Constraint(model.StorageUnits, model.TimePeriods, rule=charge_discharge_startup_complementarity_rule)

    ###########################################################################
    # 4. Ramp constraints
    ###########################################################################

    def enforce_ramp_constraints(self):
        model = self.opt_model

        def charge_ramp_up_rule(m, s, u, t):
            if t == m.InitialTime:
                return (m.PowerCharge[s, u, t] <= m.UnitInitialPowerCharge[s, u] + m.ScaledChargeRampUpLimit[s, u])

            return (m.PowerCharge[s, u, t] <= m.PowerCharge[s, u, t - 1] + m.ScaledChargeRampUpLimit[s, u])
        
        model.StorageChargeRampUp = Constraint(model.StorageUnits, model.TimePeriods, rule=charge_ramp_up_rule)

        def charge_ramp_down_rule(m, s, u, t):
            if t == m.InitialTime:
                return (m.PowerCharge[s, u, t] >= m.UnitInitialPowerCharge[s, u] - m.ScaledChargeRampDownLimit[s, u])

            return (m.PowerCharge[s, u, t] >= m.PowerCharge[s, u, t - 1] - m.ScaledChargeRampDownLimit[s, u])

        model.StorageChargeRampDown = Constraint(model.StorageUnits, model.TimePeriods, rule=charge_ramp_down_rule)

        def discharge_ramp_up_rule(m, s, u, t):
            if t == m.InitialTime:
                return (m.PowerDischarge[s, u, t] <= m.UnitInitialPowerDischarge[s, u] + m.ScaledDischargeRampUpLimit[s, u])

            return (m.PowerDischarge[s, u, t] <= m.PowerDischarge[s, u, t - 1] + m.ScaledDischargeRampUpLimit[s, u])

        model.StorageDischargeRampUp = Constraint(model.StorageUnits, model.TimePeriods, rule=discharge_ramp_up_rule)

        def discharge_ramp_down_rule(m, s, u, t):
            if t == m.InitialTime:
                return (m.PowerDischarge[s, u, t] >= m.UnitInitialPowerDischarge[s, u] - m.ScaledDischargeRampDownLimit[s, u])

            return (m.PowerDischarge[s, u, t] >= m.PowerDischarge[s, u, t - 1] - m.ScaledDischargeRampDownLimit[s, u])

        model.StorageDischargeRampDown = Constraint(model.StorageUnits, model.TimePeriods, rule=discharge_ramp_down_rule)

    ###########################################################################
    # 5. Reserve power feasibility
    ###########################################################################
    def enforce_reserve_power_constraints(self):
        
        model = self.opt_model

        def upward_reserve_feasibility_rule(m, s, u, t):
            if value(m.AllowReserveModeSwitch[s]) == 1:
                # Full net-range formulation:
                # P_net + R_up <= MaxDischarge
                return (m.PowerDischarge[s, u, t] - m.PowerCharge[s, u, t] + m.UnitUpwardReserve[s, u, t] <= m.MaxPowerDischarge[s, u, t])

            # No-switch formulation:
            # If discharging: upward reserve from discharge headroom.
            # If charging: upward reserve from reducing charge.
            return (m.PowerDischarge[s, u, t] + m.UnitUpwardReserve[s, u, t] <= m.MaxPowerDischarge[s, u, t] * m.UnitDischargeMode[s, u, t] + m.PowerCharge[s, u, t])

        model.StorageUpwardReserveFeasibility = Constraint(model.StorageUnits, model.TimePeriods, rule=upward_reserve_feasibility_rule)

        ###########################################################################
        # Downward reserve feasibility
        ###########################################################################

        def downward_reserve_feasibility_rule(m, s, u, t):
            if value(m.AllowReserveModeSwitch[s]) == 1:
                # Full net-range formulation:
                # P_net - R_down >= -MaxCharge
                return (m.PowerDischarge[s, u, t] - m.PowerCharge[s, u, t] - m.UnitDownwardReserve[s, u, t] >= -m.MaxPowerCharge[s, u, t])

            # No-switch formulation:
            # If charging: downward reserve from charge headroom.
            # If discharging: downward reserve from reducing discharge.
            return (m.PowerCharge[s, u, t] + m.UnitDownwardReserve[s, u, t] <= m.MaxPowerCharge[s, u, t] * m.UnitChargeMode[s, u, t] + m.PowerDischarge[s, u, t])

        model.StorageDownwardReserveFeasibility = Constraint(model.StorageUnits, model.TimePeriods, rule=downward_reserve_feasibility_rule)

        def reserve_ramp_rule(m, s, u, a, t):
            response_fraction = m.ResponseMinutes[a] / (60.0 * m.TimePeriodLengthHours)
            #######################################################################
            # Upward reserve
            #######################################################################
            if a in m.UpwardAncillaryServices:

                if value(m.AllowReserveModeSwitch[s]) == 1:
                    # Since scheduled ramping and reserve ramping are ket separate, this constraint says the reserve response movement itself must
                    # be reachable within response_minutes.
                    return (m.StorageReserve[s, u, a, t] <= response_fraction * (m.ScaledChargeRampDownLimit[s, u] 
                                                                                * m.UnitChargeMode[s, u, t] + m.ScaledDischargeRampUpLimit[s, u]))

                return (m.StorageReserve[s, u, a, t] <= response_fraction
                        * ( m.ScaledChargeRampDownLimit[s, u] * m.UnitChargeMode[s, u, t]
                        + m.ScaledDischargeRampUpLimit[s, u] * m.UnitDischargeMode[s, u, t]))

            if a in m.DownwardAncillaryServices:

                if value(m.AllowReserveModeSwitch[s]) == 1:
                    return (m.StorageReserve[s, u, a, t] <= response_fraction * (
                            m.ScaledDischargeRampDownLimit[s, u] * m.UnitDischargeMode[s, u, t]
                            + m.ScaledChargeRampUpLimit[s, u] ))
                return (m.StorageReserve[s, u, a, t] <= response_fraction
                        * (m.ScaledChargeRampUpLimit[s, u] * m.UnitChargeMode[s, u, t] + m.ScaledDischargeRampDownLimit[s, u] * m.UnitDischargeMode[s, u, t]))

            return Constraint.Skip

        model.StorageReserveRampLimit = Constraint(model.StorageReserveIndex, model.TimePeriods, rule=reserve_ramp_rule)

    ###########################################################################
    # 6. SoC reserve sustainment constraints
    ###########################################################################

    def enforce_soc_constraints(self):
        model = self.opt_model

        def upward_reserve_energy_requirement(m, s, t):
            return sum(m.ASSustainHours[s, a] * m.TotalReserve[s, a, t] for a in m.UpwardAncillaryServices)

        def downward_reserve_energy_requirement(m, s, t):
            return sum(m.ASSustainHours[s, a] * m.TotalReserve[s, a, t] for a in m.DownwardAncillaryServices)

        def storage_min_soc_rule(m, s, t):
            return (m.SocStorage[s, t] * m.EnergyCapacity[s]  >= m.MinEnergyCapacity[s, t] + upward_reserve_energy_requirement(m, s, t))

        model.StorageMinimumSoc = Constraint(model.Storage, model.TimePeriods, rule=storage_min_soc_rule)

        def storage_max_soc_rule(m, s, t):
            return (m.SocStorage[s, t] * m.EnergyCapacity[s] <= m.MaxEnergyCapacity[s, t] - downward_reserve_energy_requirement(m, s, t))

        model.StorageMaximumSoc = Constraint(model.Storage, model.TimePeriods, rule=storage_max_soc_rule)

    ###########################################################################
    # 7. Energy conservation
    ###########################################################################

    def enforce_energy_conservation(self):
        model = self.opt_model

        def unit_charge_energy_term(m, s, u, t):
            return (m.PowerCharge[s, u, t] * m.ChargeEfficiency[s, u])

        def unit_discharge_energy_term(m, s, u, t):
            return (m.PowerDischarge[s, u, t] / m.DischargeEfficiency[s, u])

        def unit_deployed_downward_reserve_energy_term(m, s, u, t):
            return sum(m.ReserveDeploymentFactor[a, t] * m.StorageReserve[s, u, a, t] * m.ChargeEfficiency[s, u] for a in m.DownwardAncillaryServices 
                       if (s, u, a) in m.StorageReserveIndex)

        def unit_deployed_upward_reserve_energy_term(m, s, u, t):
            return sum(m.ReserveDeploymentFactor[a, t] * m.StorageReserve[s, u, a, t] / m.DischargeEfficiency[s, u] for a in m.UpwardAncillaryServices
                if (s, u, a) in m.StorageReserveIndex)

        def net_energy_change_rule(m, s, t):
            net_power_into_storage = sum(
                unit_charge_energy_term(m, s, u, t)
                - unit_discharge_energy_term(m, s, u, t)
                + unit_deployed_downward_reserve_energy_term(m, s, u, t)
                - unit_deployed_upward_reserve_energy_term(m, s, u, t)
                for u in m.UnitsOfStorage[s]
            )

            return (net_power_into_storage * m.TimePeriodLengthHours / m.EnergyCapacity[s])

        def energy_conservation_rule(m, s, t):
            if t == m.InitialTime:
                return (m.SocStorage[s, t] == m.InitialSocStorage[s] + net_energy_change_rule(m, s, t))

            return (m.SocStorage[s, t] == m.SocStorage[s, t - 1] * m.ScaledRetentionRate[s] + net_energy_change_rule(m, s, t))

        model.StorageEnergyConservation = Constraint(model.Storage, model.TimePeriods, rule=energy_conservation_rule)

    ###########################################################################
    # 8. End-point SoC constraints
    ###########################################################################

    def enforce_endpoint_soc_constraints(self):
        model = self.opt_model

        def storage_end_point_soc_rule(m, s, t):
            if t != value(m.NumTimePeriods):
                m.soc_slack[s, t].fix(0.0)
                return Constraint.Skip

            if value(m.scheduling_problem) == 1:
                m.soc_slack[s, t].fix(0.0)
                return m.SocStorage[s, t] >= m.EndPointSocStorage[s]

            if value(m.current_market) == "DA":
                if hasattr(m, "SchedulingProblemSoC"):
                    return (m.SocStorage[s, t] + m.soc_slack[s, t] >= m.SchedulingProblemSoC[s, t])

                return (m.SocStorage[s, t] + m.soc_slack[s, t] >= m.EndPointSocStorage[s])

            if value(m.current_market) == "RT":
                if hasattr(m, "RT_SoC_requirement"):
                    return (m.SocStorage[s, t] + m.soc_slack[s, t] >= m.RT_SoC_requirement[s, t])

                return (m.SocStorage[s, t] + m.soc_slack[s, t] >= m.EndPointSocStorage[s])

            return (m.SocStorage[s, t] + m.soc_slack[s, t] >= m.EndPointSocStorage[s])

        model.EnforceEndPointSocStorage = Constraint(model.Storage, model.TimePeriods, rule=storage_end_point_soc_rule)

    ###########################################################################
    # 9. Storage cost expression
    ###########################################################################

    def define_storage_costs(self):
        model = self.opt_model

        def storage_cost_rule(m, s, t):
            charge_cost = sum(m.ChargeCost[s] * m.PowerCharge[s, u, t] * m.TimePeriodLengthHours for u in m.UnitsOfStorage[s])

            discharge_cost = sum(m.DischargeCost[s] * m.PowerDischarge[s, u, t] * m.TimePeriodLengthHours for u in m.UnitsOfStorage[s])

            startup_cost = sum(( m.ChargeStartupCost[s, u] * m.UnitChargeStartup[s, u, t] +  
                                m.DischargeStartupCost[s, u] * m.UnitDischargeStartup[s, u, t]
                                ) for u in m.UnitsOfStorage[s])

            deployed_upward_reserve_discharge_cost = sum(
                m.DischargeCost[s]
                * m.ReserveDeploymentFactor[a, t]
                * m.StorageReserve[s, u, a, t]
                * m.TimePeriodLengthHours
                for u in m.UnitsOfStorage[s]
                for a in m.UpwardAncillaryServices
                if (s, u, a) in m.StorageReserveIndex
            )

            deployed_downward_reserve_charge_cost = sum(
                m.ChargeCost[s]
                * m.ReserveDeploymentFactor[a, t]
                * m.StorageReserve[s, u, a, t]
                * m.TimePeriodLengthHours
                for u in m.UnitsOfStorage[s]
                for a in m.DownwardAncillaryServices
                if (s, u, a) in m.StorageReserveIndex
            )

            return (charge_cost + discharge_cost + startup_cost + deployed_upward_reserve_discharge_cost + deployed_downward_reserve_charge_cost)

        model.StorageOperatingCost = Expression(model.Storage, model.TimePeriods, rule=storage_cost_rule)