# -------------------------------------------------------------------------
# Storage Parser Module
# -------------------------------------------------------------------------

class StorageParser:
    """
    StorageParser is responsible for parsing storage unit data from the provided configuration and dataframes.
    It supports parsing of Generic Energy Storage Systems (GESS), Battery Energy Storage Systems (BESS),
    and Pumped Hydro Storage (PHS), and organizes their technical and operational parameters.

    Attributes:
        config (dict): Configuration dictionary loaded from YAML.
        data_df (dict): Dictionary mapping file keys to pandas DataFrames.
        storage_dict (dict): Parsed storage attributes keyed by Storage ID.
        static_storage_dict (dict): Dictionary for static storage system parameters (e.g., AS stacking level).
    """

    def __init__(self, config, data_df):
        """
        Initialize the StorageParser.

        Args:
            config (dict): Configuration dictionary loaded from YAML.
            data_df (dict): Dictionary mapping file keys to pandas DataFrames.
        """
        self.config = config
        self.data_df = data_df
        self.static_storage_dict = {}

    def parse_storage(self, bus_dict, time_keys):
        """
        Parse storage data from storage.csv file.

        Populates the storage_dict with attributes for each storage unit,
        including technical parameters, efficiencies, costs, and initial states.
        """
        # ---------------------------------------------------------
        # Parse Generic Storage (GESS)
        # ---------------------------------------------------------
        storage_dict = {}
        df_GESS = self.data_df.get("generic_storage")
        if df_GESS is not None:
            for _, row in df_GESS.iterrows():
                storage_id = str(row.get("Storage ID"))
                storage_dict[storage_id] = {
                    "storage_type": "Generic",
                    "bus": str(row.get("Bus ID")),
                    "fuel": "Storage",
                    "category": "GESS",
                    "area": bus_dict[str(row.get("Bus ID"))]["area"],
                    "zone": bus_dict[str(row.get("Bus ID"))]["zone"],
                    "in_service": bool(row.get("In Service", True)),
                    "num_units": int(row.get("Units", 1)),
                    "max_charge_rate": float(row.get("Charge Rating MW")),
                    "min_charge_rate": float(row.get("Min Charge Rating MW")),
                    "max_discharge_rate": float(row.get("Discharge Rating MW")),
                    "min_discharge_rate": float(row.get("Min Discharge Rating MW")),
                    "rated_energy_capacity": float(row.get("Rated Capacity MWh")),
                    "charge_efficiency": float(row.get("Charging Efficiency")),
                    "discharge_efficiency": float(row.get("Discharging Efficiency")),
                    "initial_state_of_charge": float(row.get("Initial SoC")),
                    "minimum_state_of_charge": float(row.get("Minimum SoC", 0.0)),
                    "maximum_state_of_charge": float(row.get("Maximum SoC", 1.0)),
                    "end_state_of_charge": float(row.get("End of day SoC", row.get("Initial SoC"))),
                    "ramp_up_input_60min": float(row.get("Charging RampUP MW/min", row.get("max_charge_rate")))*60,
                    "ramp_down_input_60min": float(row.get("Charging RampDOWN MW/min", row.get("max_charge_rate")))*60,
                    "ramp_up_output_60min": float(row.get("Discharging RampUP MW/min", row.get("max_discharge_rate")))*60,
                    "ramp_down_output_60min": float(row.get("Discharging RampDOWN MW/min", row.get("max_discharge_rate")))*60,
                    "discharge_cost": float(row.get("Discharging Cost $/MWh")),
                    "charge_cost": float(row.get("Charging Cost $/MWh")),
                    "discharge_startup_cost": float(row.get("Discharging Startup Cost $/unit", 0.0)),
                    "charge_startup_cost": float(row.get("Charging Startup Cost $/unit", 0.0)),
                    "as_participant": bool(row.get("AS Participant", False)),
                    "allow_reserve_mode_switch": bool(row.get("Allow Reserve Mode Switch", False))
                }
                temp_dict =  storage_dict[storage_id]
                temp_dict["ess_smax"] = {
                    "data_type": "time_series",
                    "values": [temp_dict["rated_energy_capacity"]*temp_dict["maximum_state_of_charge"]] * len(time_keys)
                }
                temp_dict["ess_smin"] = {
                    "data_type": "time_series",
                    "values": [temp_dict["rated_energy_capacity"]*temp_dict["minimum_state_of_charge"]] * len(time_keys)
                }
                storage_dict[storage_id]["ess_disch_pmax"] = {
                    "data_type": "time_series",
                    "values": [temp_dict["max_discharge_rate"]] * len(time_keys)
                }
                storage_dict[storage_id]["ess_disch_pmin"] = {
                    "data_type": "time_series",
                    "values": [temp_dict["min_discharge_rate"]] * len(time_keys)
                }
                storage_dict[storage_id]["ess_ch_pmax"] = {
                    "data_type": "time_series",
                    "values": [temp_dict["max_charge_rate"]] * len(time_keys)
                }
                storage_dict[storage_id]["ess_ch_pmin"] = {
                    "data_type": "time_series",
                    "values": [temp_dict["min_charge_rate"]] * len(time_keys)
                }

        

        return storage_dict