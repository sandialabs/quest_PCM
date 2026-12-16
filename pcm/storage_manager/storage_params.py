from pyomo.environ import *
from egret.model_library.unit_commitment.status_vars import _is_relaxed
from egret.model_library.unit_commitment.uc_utils import uc_time_helper


class StorageParams:
    """
    Unified unit-level storage parameter initializer.
    """

    def __init__(self, pyomo_model):
        self.opt_model = pyomo_model
        self.baseMVA_val = pyomo_model.model_data.data["system"]["baseMVA"]
        self.TimeMapper = uc_time_helper(pyomo_model.TimePeriods)

        self.storage_attrs = pyomo_model.model_data.attributes(element_type="storage")
        self.system_attrs = pyomo_model.model_data.data.get("system", {})

        self.storage_names = list(self.storage_attrs.get("names", []))

        self._build_sets()

    ###########################################################################
    # Helper functions
    ###########################################################################

    def _attr(self, name, default=None):
        return self.storage_attrs.get(name, default if default is not None else {})

    def _system_attr(self, name, default=None):
        return self.system_attrs.get(name, default)

    def _normalize_power(self, mw):
        return mw/self.baseMVA_val

    def _normalize_energy(self, mwh):
        return mwh/self.baseMVA_val

    def _num_units(self, s):
        return int(self.storage_attrs.get("num_units", {}).get(s, 1))

    def _to_per_unit_rating(self, s, value):
        return value / max(self._num_units(s), 1)

    def _to_total_energy_capacity(self, s, value):
        return value

    def _scaled_ramp_limit(self, mw_per_hour):
        """
        Convert MW/hour into MW movement per model time interval
        """
        m = self.opt_model
        return mw_per_hour * value(m.TimePeriodLengthHours)
    
    def _get_storage_scalar(self, names, s, default=0.0):
        """
        Read a storage-level scalar using the first available attribute name.
        """
        for name in names:
            d = self.storage_attrs.get(name, {})
            if d is not None and s in d:
                return d[s]
        return default

    def _get_unit_scalar(self, names, s, u, default=0.0):
        """
        Read a unit-level scalar if available.

        Supports either:
            attr[s] = value

        or:
            attr[s][u] = value
        """
        for name in names:
            d = self.storage_attrs.get(name, {})
            if d is None or s not in d:
                continue

            value = d[s]

            if isinstance(value, dict):
                if u in value:
                    return value[u]
                if str(u) in value:
                    return value[str(u)]
            else:
                return value

        return default
    
    def _get_storage_time_value(self, names, s, t, default=0.0):
        """
        Read storage-level time-varying data if available.
        Falls back to storage-level scalar data.

        Supports:
            attr[s] = scalar
            attr[s] = time_series-like object handled by TimeMapper
        """
        for name in names:
            raw = self.storage_attrs.get(name, {})
            if not raw or s not in raw:
                continue

            mapped = self.TimeMapper(raw)

            if (s, t) in mapped:
                return mapped[s, t]

            value_s = raw[s]

            if not isinstance(value_s, dict):
                return value_s

        return default
    
    def _get_unit_time_value(self, names, s, u, t, default=0.0):
        """
        Read time-varying unit-level data if available.

        Most storage data will probably be storage-level, so this first checks
        unit-level dictionaries and then falls back to storage-level time data.
        """
        for name in names:
            raw = self.storage_attrs.get(name, {})
            if not raw or s not in raw:
                continue

            value = raw[s]

            if isinstance(value, dict):
                if u in value:
                    unit_value = value[u]
                elif str(u) in value:
                    unit_value = value[str(u)]
                else:
                    unit_value = None

                if isinstance(unit_value, dict):
                    mapped = self.TimeMapper({s: unit_value})
                    if (s, t) in mapped:
                        return mapped[s, t]
                elif unit_value is not None:
                    return unit_value

        return self._get_storage_time_value(names, s, t, default)
    
    ###########################################################################
    # Sets
    ###########################################################################

    def _build_sets(self):
        model = self.opt_model

        if not hasattr(model, "Storage"):
            model.Storage = Set(initialize=self.storage_names)

        units_by_storage = {s: list(range(self._num_units(s))) for s in self.storage_names}

        storage_units = [(s, u) for s in self.storage_names for u in units_by_storage[s]]

        model.StorageUnits = Set(dimen=2, initialize=storage_units)

        model.UnitsOfStorage = Set(
            model.Storage,
            initialize=lambda m, s: units_by_storage.get(s, [])
        )

        model.AncillaryServices = Set(
            initialize=["regup", "regdown", "sp", "nsp", "supp", "flexup", "flexdown"]
        )

        model.UpwardAncillaryServices = Set(
            initialize=["regup", "sp", "nsp", "supp", "flexup"]
        )

        model.DownwardAncillaryServices = Set(
            initialize=["regdown", "flexdown"]
        )

        model.StorageReserveIndex = Set(
            dimen=3,
            initialize=[
                (s, u, a)
                for (s, u) in storage_units
                for a in ["regup", "regdown", "sp", "nsp", "supp", "flexup", "flexdown"]
            ]
        )

    ###########################################################################
    # Public initializer
    ###########################################################################

    def initialize_all_storage_params(self):
        #self.delete_egret_params()
        self.initialize_common_storage_params()
        self.initialize_unit_storage_params()
        self.initialize_ancillary_service_params()
        self.initialize_relaxed_storage_params()

    def delete_egret_params(self):
        model = self.opt_model
        legacy_components = [
        "MaximumEnergyStorage",
        "MinimumSocStorage",
        "MaximumSocStorage",
        "EndPointSocStorage",
        "MaximumPowerInputStorage",
        "MinimumPowerInputStorage",
        "MaximumPowerOutputStorage",
        "MinimumPowerOutputStorage",
        "InputEfficiencyEnergy",
        "OutputEfficiencyEnergy",
        "StorageSocOnT0",
        "StoragePowerInputOnT0",
        "StoragePowerOutputOnT0",
        "NominalRampUpLimitStorageOutput",
        "NominalRampDownLimitStorageOutput",
        "NominalRampUpLimitStorageInput",
        "NominalRampDownLimitStorageInput",
        "ScaledNominalRampUpLimitStorageInput",
        "ScaledNominalRampDownLimitStorageInput",
        "ScaledNominalRampUpLimitStorageOutput",
        "ScaledNominalRampDownLimitStorageOutput"]
        for comp_name in legacy_components:
            if hasattr(model, comp_name):
                model.del_component(getattr(model, comp_name))
    ###########################################################################
    # Common storage-level parameters
    ###########################################################################

    def initialize_common_storage_params(self):
        model = self.opt_model

        model.current_market = Param(
            initialize=model.model_data.data["current_market"],
            within=Any
        )

        model.scheduling_problem = Param(
            within=Binary,
            default=0,
            initialize=model.model_data.data.get("scheduling_problem", 0)
        )

        model.NumStorageUnits = Param(
            model.Storage,
            within=PositiveIntegers,
            initialize=lambda m, s: self._num_units(s)
        )

        #######################################################################
        # SoC parameters
        #######################################################################

        model.InitialSocStorage = Param(
            model.Storage,
            within=PercentFraction,
            initialize=self.storage_attrs.get("initial_state_of_charge")
        )

        #######################################################################
        # Energy capacity
        #######################################################################
        def rated_energy_capacity(m, s):
            mwh = self._get_storage_scalar(
                ["rated_energy_capacity"],
                s,
                default=0.0
            )
            return self._normalize_energy(mwh)
        
        model.EnergyCapacity =  Param(
            model.Storage,
            within=NonNegativeReals,
            initialize=rated_energy_capacity
        )

        def max_energy_capacity_init(m, s, t):
            mwh = self._get_storage_time_value(
                ["ess_smax"],
                s,
                t,
                default=0.0
            )

            return self._normalize_energy(mwh)

        model.MaxEnergyCapacity = Param(
            model.Storage,
            model.TimePeriods,
            within=NonNegativeReals,
            initialize=max_energy_capacity_init
        )

        def min_energy_capacity_init(m, s, t):
            mwh = self._get_storage_time_value(
                ["ess_smin"],
                s,
                t,
                default=0.0
            )

            return self._normalize_energy(mwh)
        
        model.MinEnergyCapacity = Param(
            model.Storage,
            model.TimePeriods,
            within=NonNegativeReals,
            initialize=min_energy_capacity_init
        )
        #######################################################################
        # Market-specific SoC requirements
        #######################################################################

        if value(model.current_market) == "RT":
            model.RT_SoC_requirement = Param(
                model.Storage,
                model.TimePeriods,
                within=PercentFraction,
                initialize=self.TimeMapper(
                    self.storage_attrs.get("RT_SoC_requirement", {})
                )
            )

        if value(model.current_market) == "DA" and value(model.scheduling_problem) == 0:
            model.SchedulingProblemSoC = Param(
                model.Storage,
                model.TimePeriods,
                within=PercentFraction,
                initialize=self.TimeMapper(
                    self.storage_attrs.get("scheduling_problem_soc", {})
                )
            )

        # Default AS response time
        response_attr_by_as = {
                    "regup": 5,
                    "regdown": 5,
                    "sp": 10,
                    "nsp": 10,
                    "supp": 30,
                    "flexup": 20,
                    "flexdown": 20
                }
        model.ResponseMinutes = Param(
            model.AncillaryServices,
            within=NonNegativeReals,
            initialize=lambda m, a: response_attr_by_as[a]
        )
        # Default AS sustain time
    
        if value(model.current_market) == "DA":
            default_as_time = self.system_attrs.get("AS_time_DA", 1.0)
        else:
            default_as_time = self.system_attrs.get("AS_time_RT", 0.5)

        model.DefaultASSustainHours = Param(
            within=NonNegativeReals,
            initialize=default_as_time
        )

        model.AS_SoC_time_requirement = Param(
            within=NonNegativeReals,
            initialize=default_as_time
        )

        model.RT_SOC_deviation_penalty = Param(
            within=NonNegativeReals,
            initialize=model.LoadMismatchPenalty / 10
        )

        #######################################################################
        # Reserve deployment factors
        #######################################################################

        deployment_attr_by_as = {
            "regup": "regulation_up_deployed",
            "regdown": "regulation_down_deployed",
            "sp": "spinning_reserve_deployed",
            "nsp": "nonspinning_reserve_deployed",
            "supp": "supplemental_reserve_deployed",
            "flexup": "flexramp_up_deployed",
            "flexdown": "flexramp_down_deployed"
        }

        def deployment_factor_init(m, a, t):
            if value(m.current_market) == "DA":
                return 0.0

            attr_name = deployment_attr_by_as[a]
            raw = self.system_attrs.get(attr_name, {})

            if not raw:
                return 0.0

            mapped = self.TimeMapper(raw)

            if t in mapped:
                return mapped[t]

            return 0.0

        model.ReserveDeploymentFactor = Param(
            model.AncillaryServices,
            model.TimePeriods,
            within=PercentFraction,
            default=0.0,
            initialize=deployment_factor_init
        )

        
    ###########################################################################
    # Unit-level storage parameters
    ###########################################################################

    def initialize_unit_storage_params(self):
        model = self.opt_model

        #######################################################################
        # Unit-level charge and discharge ratings
        #######################################################################

        def max_charge_init(m, s, u, t):
            value_mw = self._get_unit_time_value(
                ["ess_ch_pmax"],
                s,
                u,
                t,
                default=0.0
            )

            value_mw = self._to_per_unit_rating(s, value_mw)
            return self._normalize_power(value_mw)

        def min_charge_init(m, s, u, t):
            value_mw = self._get_unit_time_value(
                ["ess_ch_pmin"],
                s,
                u,
                t,
                default=0.0
            )

            value_mw = self._to_per_unit_rating(s, value_mw)
            return self._normalize_power(value_mw)

        def max_discharge_init(m, s, u, t):
            value_mw = self._get_unit_time_value(
                ["ess_disch_pmax"],
                s,
                u,
                t,
                default=0.0
            )

            value_mw = self._to_per_unit_rating(s, value_mw)
            return self._normalize_power(value_mw)

        def min_discharge_init(m, s, u, t):
            value_mw = self._get_unit_time_value(
                ["ess_disch_pmin"],
                s,
                u,
                t,
                default=0.0
            )

            value_mw = self._to_per_unit_rating(s, value_mw)
            return self._normalize_power(value_mw)

        model.MaxPowerCharge = Param(
            model.StorageUnits,
            model.TimePeriods,
            within=NonNegativeReals,
            default=0.0,
            initialize=max_charge_init
        )

        model.MinPowerCharge = Param(
            model.StorageUnits,
            model.TimePeriods,
            within=NonNegativeReals,
            default=0.0,
            initialize=min_charge_init
        )

        model.MaxPowerDischarge = Param(
            model.StorageUnits,
            model.TimePeriods,
            within=NonNegativeReals,
            default=0.0,
            initialize=max_discharge_init
        )

        model.MinPowerDischarge = Param(
            model.StorageUnits,
            model.TimePeriods,
            within=NonNegativeReals,
            default=0.0,
            initialize=min_discharge_init
        )

        #######################################################################
        # Efficiencies
        #######################################################################

        model.ChargeEfficiency = Param(
            model.StorageUnits,
            within=PercentFraction,
            default=0.95,
            initialize=lambda m, s, u: self._get_unit_scalar(
                ["charge_efficiency"],
                s,
                u,
                default=0.95
            )
        )

        model.DischargeEfficiency = Param(
            model.StorageUnits,
            within=PercentFraction,
            default=0.95,
            initialize=lambda m, s, u: self._get_unit_scalar(
                ["discharge_efficiency"],
                s,
                u,
                default=0.95
            )
        )

        #######################################################################
        # Costs
        #######################################################################
        model.ChargeStartupCost = Param(
            model.StorageUnits,
            within=NonNegativeReals,
            default=0.0,
            initialize=lambda m, s, u: self._get_unit_scalar(
                ["charge_startup_cost"],
                s,
                u,
                default=0.0
            )
        )

        model.DischargeStartupCost = Param(
            model.StorageUnits,
            within=NonNegativeReals,
            default=0.0,
            initialize=lambda m, s, u: self._get_unit_scalar(
                ["discharge_startup_cost"],
                s,
                u,
                default=0.0
            )
        )

        #######################################################################
        # Scaled ramp limits
        #######################################################################
        def charge_ramp_up_init(m, s, u):
            value_mw_per_min = self._get_unit_scalar(["ramp_up_input_60min"], s, u, default=1e6)
            value_mw_per_min = self._to_per_unit_rating(s, value_mw_per_min)
            return self._scaled_ramp_limit(value_mw_per_min)

        def charge_ramp_down_init(m, s, u):
            value_mw_per_min = self._get_unit_scalar(["ramp_down_input_60min"], s, u, default=1e6)
            value_mw_per_min = self._to_per_unit_rating(s, value_mw_per_min)
            return self._scaled_ramp_limit(value_mw_per_min)

        def discharge_ramp_up_init(m, s, u):
            value_mw_per_min = self._get_unit_scalar(["ramp_up_output_60min"], s, u, default=1e6)
            value_mw_per_min = self._to_per_unit_rating(s, value_mw_per_min)
            return self._scaled_ramp_limit(value_mw_per_min)
        
        def discharge_ramp_down_init(m, s, u):
            value_mw_per_min = self._get_unit_scalar(["ramp_down_output_60min"], s, u, default=1e6)
            value_mw_per_min = self._to_per_unit_rating(s, value_mw_per_min)
            return self._scaled_ramp_limit(value_mw_per_min)

        model.ScaledChargeRampUpLimit = Param(
            model.StorageUnits,
            within=NonNegativeReals,
            default=1e6,
            initialize=charge_ramp_up_init
        )

        model.ScaledChargeRampDownLimit = Param(
            model.StorageUnits,
            within=NonNegativeReals,
            default=1e6,
            initialize=charge_ramp_down_init
        )

        model.ScaledDischargeRampUpLimit = Param(
            model.StorageUnits,
            within=NonNegativeReals,
            default=1e6,
            initialize=discharge_ramp_up_init
        )

        model.ScaledDischargeRampDownLimit = Param(
            model.StorageUnits,
            within=NonNegativeReals,
            default=1e6,
            initialize=discharge_ramp_down_init
        )

        #######################################################################
        # Initial unit modes
        #######################################################################

        model.InitialChargeMode = Param(
            model.StorageUnits,
            within=Binary,
            default=0,
            initialize=lambda m, s, u: int(
                self._get_unit_scalar(
                    ["initial_charge_mode"],
                    s,
                    u,
                    default=0
                )
            )
        )

        model.InitialDischargeMode = Param(
            model.StorageUnits,
            within=Binary,
            default=0,
            initialize=lambda m, s, u: int(
                self._get_unit_scalar(
                    ["initial_discharge_mode"],
                    s,
                    u,
                    default=0
                )
            )
        )

        #######################################################################
        # Initial power
        #######################################################################

        model.UnitInitialPowerCharge = Param(
            model.StorageUnits,
            within=Any,
            default=0.0,
            initialize=lambda m, s, u: self._normalize_power(
                self._get_unit_scalar(
                    ["initial_charge_mw"],
                    s,
                    u,
                    default=0.0
                )
            )
        )

        model.UnitInitialPowerDischarge = Param(
            model.StorageUnits,
            within=Any,
            default=0.0,
            initialize=lambda m, s, u: self._normalize_power(
                self._get_unit_scalar(
                    ["initial_discharge_mw"],
                    s,
                    u,
                    default=0.0
                )
            )
        )

    ###########################################################################
    # Ancillary service parameters
    ###########################################################################
    def initialize_ancillary_service_params(self):
        model = self.opt_model

        model.StorageASParticipant = Param(
            model.Storage,
            within=Binary,
            default=0,
            initialize=self.storage_attrs.get("as_participant", {}))

        model.AllowReserveModeSwitch = Param(
            model.Storage,
            within=Binary,
            default=0,
            initialize=self.storage_attrs.get("allow_reserve_mode_switch", {}))
        #######################################################################
        # AS sustain hours
        #######################################################################

        def as_sustain_init(m, s, a):
            sustain = self.storage_attrs.get("as_sustain_hours", {})

            if s in sustain:
                sustain_value = sustain[s]

                if isinstance(sustain_value, dict):
                    return sustain_value.get(a, value(m.DefaultASSustainHours))

                return sustain_value

            return value(m.DefaultASSustainHours)

        model.ASSustainHours = Param(
            model.Storage,
            model.AncillaryServices,
            within=NonNegativeReals,
            default=value(model.DefaultASSustainHours),
            initialize=as_sustain_init
        )

    ###########################################################################
    # Relaxed formulation fixed values
    ###########################################################################

    def initialize_relaxed_storage_params(self):
        model = self.opt_model

        if not _is_relaxed(model):
            return

        model.FixedStorageChargeMode = Param(
            model.StorageUnits,
            model.TimePeriods,
            within=Any,
            default=None,
            initialize=lambda m, s, u, t: self._get_unit_time_value(
                        ["FixedStorageChargeMode"],
                        s, u, t, default=None))

        model.FixedStorageDischargeMode = Param(
            model.StorageUnits,
            model.TimePeriods,
            within=Any,
            default=None,
            initialize=lambda m, s, u, t: self._get_unit_time_value(
                ["FixedStorageDischargeMode"],
                s, u, t, default=None))
