from pyomo.environ import *
from egret.model_library.unit_commitment.status_vars import _is_relaxed


class StorageVars:
    """
    Defines variables and aggregate expressions for unified unit-level storage.

    """

    def __init__(self, pyomo_model):
        self.opt_model = pyomo_model

    def define_storage_vars(self):
        model = self.opt_model

        # Legacy variables from EGRET, define but fix to zero
        model.InputStorage = Var(model.Storage, model.TimePeriods, within=Reals)
        model.OutputStorage = Var(model.Storage, model.TimePeriods, within=Reals)
        for s in model.Storage:
            for t in model.TimePeriods:
                model.InputStorage[s, t].fix(0)
                model.OutputStorage[s, t].fix(0)
                
        #######################################################################
        # Unit-level charge/discharge mode variables
        #######################################################################

        if _is_relaxed(model):
            mode_domain = UnitInterval
            startup_domain = UnitInterval
        else:
            mode_domain = Binary
            startup_domain = Binary

        model.UnitChargeMode = Var(
            model.StorageUnits,
            model.TimePeriods,
            within=mode_domain
        )

        model.UnitDischargeMode = Var(
            model.StorageUnits,
            model.TimePeriods,
            within=mode_domain
        )

        #######################################################################
        # Unit-level startup variables
        #######################################################################

        model.UnitChargeStartup = Var(
            model.StorageUnits,
            model.TimePeriods,
            within=UnitInterval
        )

        model.UnitDischargeStartup = Var(
            model.StorageUnits,
            model.TimePeriods,
            within=UnitInterval
        )

        #######################################################################
        # Unit-level charge/discharge power variables
        #######################################################################

        def charge_power_bounds_rule(m, s, u, t):
            return 0.0, m.MaxPowerCharge[s, u, t]

        def discharge_power_bounds_rule(m, s, u, t):
            return 0.0, m.MaxPowerDischarge[s, u, t]

        model.PowerCharge = Var(
            model.StorageUnits,
            model.TimePeriods,
            within=NonNegativeReals,
            bounds=charge_power_bounds_rule
        )

        model.PowerDischarge = Var(
            model.StorageUnits,
            model.TimePeriods,
            within=NonNegativeReals,
            bounds=discharge_power_bounds_rule
        )

        #######################################################################
        # Storage-level SoC variables
        #######################################################################
        model.SocStorage = Var(
            model.Storage,
            model.TimePeriods,
            within=PercentFraction
        )

        model.soc_slack = Var(
            model.Storage,
            model.TimePeriods,
            within=PercentFraction
        )

        #######################################################################
        # Ancillary service reserve variables
        #######################################################################
        # No reserve commitment binaries.
        # No reserve stacking binaries.
        #
        # Reserve variables are continuous and bounded directly by charge or
        # discharge capability.
        #######################################################################

        def reserve_bounds_rule(m, s, u, a, t):
            if not value(m.StorageASParticipant[s]):
                return 0.0, 0.0
            
            if value(m.AllowReserveModeSwitch[s]) == 1:
                return (0.0, m.MaxPowerCharge[s, u, t] + m.MaxPowerDischarge[s, u, t])

            if a in m.DownwardAncillaryServices:
                return 0.0, m.MaxPowerCharge[s, u, t]

            return 0.0, m.MaxPowerDischarge[s, u, t]

        model.StorageReserve = Var(model.StorageReserveIndex, model.TimePeriods, within=NonNegativeReals, bounds=reserve_bounds_rule)

        #######################################################################
        # Fix relaxed variables if fixed values are supplied
        #######################################################################

        if _is_relaxed(model):
            self._fix_relaxed_storage_vars()

        #######################################################################
        # Aggregate expressions
        #######################################################################

        self._define_storage_expressions()

    def _fix_relaxed_storage_vars(self):
        """
        Optional fixing for relaxed formulations.

        This assumes params may exist:
            model.FixedStorageChargeMode[s, u, t]
            model.FixedStorageDischargeMode[s, u, t]

        If the fixed value is None, the variable is left unfixed.
        """

        model = self.opt_model

        if hasattr(model, "FixedStorageChargeMode"):
            for s, u in model.StorageUnits:
                for t in model.TimePeriods:
                    fixed_val = value(
                        model.FixedStorageChargeMode[s, u, t],
                        exception=False
                    )

                    if fixed_val is not None:
                        model.UnitChargeMode[s, u, t].fix(fixed_val)

        if hasattr(model, "FixedStorageDischargeMode"):
            for s, u in model.StorageUnits:
                for t in model.TimePeriods:
                    fixed_val = value(
                        model.FixedStorageDischargeMode[s, u, t],
                        exception=False
                    )

                    if fixed_val is not None:
                        model.UnitDischargeMode[s, u, t].fix(fixed_val)

    def _define_storage_expressions(self):
        model = self.opt_model

        #######################################################################
        # Total charge power by storage plant
        #######################################################################

        def total_charge_rule(m, s, t):
            return sum(
                m.PowerCharge[s, u, t]
                for u in m.UnitsOfStorage[s]
            )

        model.TotalPowerCharge = Expression(
            model.Storage,
            model.TimePeriods,
            rule=total_charge_rule
        )

        #######################################################################
        # Total discharge power by storage plant
        #######################################################################

        def total_discharge_rule(m, s, t):
            return sum(
                m.PowerDischarge[s, u, t]
                for u in m.UnitsOfStorage[s]
            )

        model.TotalPowerDischarge = Expression(
            model.Storage,
            model.TimePeriods,
            rule=total_discharge_rule
        )

        def unit_upward_reserve_rule(m, s, u, t):
            return sum(
                m.StorageReserve[s, u, a, t]
                for a in m.UpwardAncillaryServices
                if (s, u, a) in m.StorageReserveIndex
            )

        model.UnitUpwardReserve = Expression(
            model.StorageUnits,
            model.TimePeriods,
            rule=unit_upward_reserve_rule
        )
        def unit_downward_reserve_rule(m, s, u, t):
            return sum(
                m.StorageReserve[s, u, a, t]
                for a in m.DownwardAncillaryServices
                if (s, u, a) in m.StorageReserveIndex
            )

        model.UnitDownwardReserve = Expression(
            model.StorageUnits,
            model.TimePeriods,
            rule=unit_downward_reserve_rule
        )
        #######################################################################
        # Total reserve by storage plant and AS product
        #######################################################################

        def total_reserve_rule(m, s, a, t):
            return sum(
                m.StorageReserve[s, u, a, t]
                for u in m.UnitsOfStorage[s]
                if (s, u, a) in m.StorageReserveIndex
            )

        model.TotalReserve = Expression(
            model.Storage,
            model.AncillaryServices,
            model.TimePeriods,
            rule=total_reserve_rule
        )

        #######################################################################
        # Total upward reserve by storage plant
        #######################################################################

        def total_upward_reserve_rule(m, s, t):
            return sum(
                m.TotalReserve[s, a, t]
                for a in m.UpwardAncillaryServices
            )

        model.TotalUpwardReserve = Expression(
            model.Storage,
            model.TimePeriods,
            rule=total_upward_reserve_rule
        )

        #######################################################################
        # Total downward reserve by storage plant
        #######################################################################

        def total_downward_reserve_rule(m, s, t):
            return sum(
                m.TotalReserve[s, a, t]
                for a in m.DownwardAncillaryServices
            )

        model.TotalDownwardReserve = Expression(
            model.Storage,
            model.TimePeriods,
            rule=total_downward_reserve_rule
        )

        #######################################################################
        # Deployed reserve energy-equivalent power terms
        #######################################################################

        def deployed_upward_reserve_rule(m, s, t):
            return sum(
                m.ReserveDeploymentFactor[a, t] * m.TotalReserve[s, a, t]
                for a in m.UpwardAncillaryServices
            )

        model.DeployedUpwardReserve = Expression(
            model.Storage,
            model.TimePeriods,
            rule=deployed_upward_reserve_rule
        )

        def deployed_downward_reserve_rule(m, s, t):
            return sum(
                m.ReserveDeploymentFactor[a, t] * m.TotalReserve[s, a, t]
                for a in m.DownwardAncillaryServices
            )

        model.DeployedDownwardReserve = Expression(
            model.Storage,
            model.TimePeriods,
            rule=deployed_downward_reserve_rule
        )

        #######################################################################
        # Total input/output including reserve deployment
        #######################################################################

        def total_input_with_reserve_rule(m, s, t):
            return (
                m.TotalPowerCharge[s, t]
                + m.DeployedDownwardReserve[s, t]
            )

        model.TotalStorageInput = Expression(
            model.Storage,
            model.TimePeriods,
            rule=total_input_with_reserve_rule
        )

        def total_output_with_reserve_rule(m, s, t):
            return (
                m.TotalPowerDischarge[s, t]
                + m.DeployedUpwardReserve[s, t]
            )

        model.TotalStorageOutput = Expression(
            model.Storage,
            model.TimePeriods,
            rule=total_output_with_reserve_rule
        )