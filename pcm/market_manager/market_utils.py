import numpy as np
import rainflow
from collections import defaultdict
from pyomo.environ import value
from datetime import datetime

def _preallocated_list(other_iter):
        """Create a preallocated list."""
        return [None for _ in other_iter]

def _time_series_dict(values):
    """Create a time series dictionary."""
    return {'data_type': 'time_series', 'values': values}

def build_time_sets(total_days, DA_lookahead_hours, RT_resolution = None, RT_lookahead_periods = None):
    '''
    Build time sets for Day-Ahead (DA) and Real-Time (RT) markets.

    Args:
        total_days: Total number of days for which the time sets are to be created.
        DA_lookahead_hours: Number of hours to look ahead in the Day-Ahead market.
        RT_resolution: Resolution of the Real-Time market in minutes.
        RT_lookahead_periods: Number of periods to look ahead in the Real-Time market.

    Returns:
        DA_time_sets: A dictionary where keys are day indices and values are lists of hourly time indices.
        RT_time_sets: A dictionary where keys are day indices and values are lists of sub-hourly time indices.
    '''
    DA_time_sets = {}
    RT_time_sets = {}
    for day in range(total_days):
        # DA: Each day starts at hour 1, includes 24 hours plus lookahead
        DA_start = day * 24 + 1
        DA_end = DA_start + 24 + DA_lookahead_hours
        DA_time_sets[day] = list(range(DA_start, DA_end))

        # RT: Each day starts at sub-hourly index 1, includes all RT periods plus lookahead
        if RT_resolution is not None:
            RT_start = day * 24 * 60/(RT_resolution) + 1
            RT_end = RT_start + (24) * 60/(RT_resolution) + RT_lookahead_periods
            RT_time_sets[day] = list(range(int(RT_start), int(RT_end)))
    return DA_time_sets, RT_time_sets

def fix_slow_units(source_model, target_model, data_resolution_minutes):
    data_per_hour = int(60 / data_resolution_minutes)
    for (_, source_gen_dict), (_, target_gen_dict) in zip(
        source_model.elements(element_type='generator', generator_type='thermal'),
        target_model.elements(element_type='generator', generator_type='thermal')
    ):
        if source_gen_dict["fast_start"] == True:
            continue
        hourly_commitment_values = source_gen_dict['commitment']["values"]
        target_gen_dict['fixed_commitment'] = {
            'data_type': 'time_series',
            'values': [v for v in hourly_commitment_values for _ in range(data_per_hour)]
        }
        # Fix regulation provider binary variables if present
        if 'regulation_provider' in source_gen_dict:
            hourly_reg_values = source_gen_dict['regulation_provider']["values"]
            target_gen_dict['fixed_regulation'] = {
                'data_type': 'time_series',
                'values': [v for v in hourly_reg_values for _ in range(data_per_hour)]
            }

def fix_all_binaries(source_model, target_model, data_resolution_minutes, pricing_problem=None):
    '''
    Fix binary variables from source model to target model by expanding hourly values to match target model's resolution.

    Args:
        source_model: The source model containing the binary variables to be fixed.
        target_model: The target model where the binary variables will be fixed.
        data_resolution_minutes: The resolution of the target model in minutes.
        pricing_problem: Optional; specify if the pricing problem is 'CHP'.

    Returns:
        None
    '''
    data_per_hour = int(60 / data_resolution_minutes)

    # Fix storage binary variables
    for (_, source_storage_dict), (_, target_storage_dict) in zip(
        source_model.elements(element_type='storage'),
        target_model.elements(element_type='storage')
    ):
        # Expand input/output binary variables to match target resolution
        target_storage_dict["FixedStorageChargeMode"] = {}
        for unit_key, unit_dict in source_storage_dict["Unit_ChargeMode"].items():
            u = unit_key[1]
            hourly_vals = unit_dict["values"]
            target_storage_dict["FixedStorageChargeMode"][u] = {
                "data_type": "time_series",
                "values": [
                    int(round(v))
                    for v in hourly_vals
                    for _ in range(data_per_hour)
                ],
            }
        target_storage_dict["FixedStorageDischargeMode"] = {}
        for unit_key, unit_dict in source_storage_dict["Unit_DischargeMode"].items():
            u = unit_key[1]
            hourly_vals = unit_dict["values"]
            target_storage_dict["FixedStorageDischargeMode"][u] = {
                "data_type": "time_series",
                "values": [
                    int(round(v))
                    for v in hourly_vals
                    for _ in range(data_per_hour)
                ],
            }
      
        
    # # If pricing problem is CHP, skip generator binaries. Not available for now
    # if pricing_problem == 'CHP':
    #     return
    # Fix generator binary variables
    for (_, source_gen_dict), (_, target_gen_dict) in zip(
        source_model.elements(element_type='generator', generator_type='thermal'),
        target_model.elements(element_type='generator', generator_type='thermal')
    ):
        hourly_commitment_values = source_gen_dict['commitment']["values"]
        target_gen_dict['fixed_commitment'] = {
            'data_type': 'time_series',
            'values': [v for v in hourly_commitment_values for _ in range(data_per_hour)]
        }
        # Fix regulation provider binary variables if present
        if 'regulation_provider' in source_gen_dict:
            hourly_reg_values = source_gen_dict['regulation_provider']["values"]
            target_gen_dict['fixed_regulation'] = {
                'data_type': 'time_series',
                'values': [v for v in hourly_reg_values for _ in range(data_per_hour)]
            }

def fix_penalties_egret(egret_model, penalty_data, scaling_factor):
    '''
    Fix penalty parameters in the Pyomo model based on provided penalty data.

    Args:
        pyomo_model: The Pyomo model where penalties will be fixed.
        penalty_data: A dictionary containing penalty values for various constraints.
    '''
    egret_model.data["system"]["load_mismatch_cost"] = penalty_data.get("Curtailment_penalty")*scaling_factor
    egret_model.data["system"]["reserve_shortfall_cost"] = penalty_data.get("DA_reserve_shortfall_penalty")*scaling_factor
    egret_model.data["system"]["regulation_penalty_price"] = penalty_data.get("Reg_shortfall_penalty")*scaling_factor
    egret_model.data["system"]["spinning_reserve_penalty_price"] = penalty_data.get("Spin_shortfall_penalty")*scaling_factor
    egret_model.data["system"]["non_spinning_reserve_penalty_price"] = penalty_data.get("Nonspin_shortfall_penalty")*scaling_factor
    egret_model.data["system"]["supplemental_reserve_penalty_price"] = penalty_data.get("Supplemental_reserve_shortfall_penalty")*scaling_factor
    egret_model.data["system"]["flexible_ramp_penalty_price"] = penalty_data.get("Flexramp_shortfall_penalty")*scaling_factor
    egret_model.data["system"]["contingency_flow_violation_cost"] = penalty_data.get("Contingency_flow_violation_penalty")*scaling_factor
 
def soc_limit_validator(es_soc):
    '''
    Validates the state of charge (SoC) values for energy storage systems.

    Args:
        es_soc: A single value or a list of state of charge values.

    Returns:
        A list of validated state of charge values, ensuring they are within the range [0, 1].
        If a scalar is provided, returns a scalar.
    '''
    is_scalar = isinstance(es_soc, float)
    if is_scalar:
        es_soc = [es_soc]
    validated_soc = []
    for soc_level in es_soc:
        # Check for values slightly above 1.0 (tolerance 1e-5)
        if soc_level - 1 > 0:
            if soc_level - 1 > 1e-5:
                raise ValueError(f"State of Charge {soc_level} exceeds 1.0")
            soc_level = 1
        # Check for values slightly below 0.0 (tolerance 1e-5)
        if soc_level < 0:
            if soc_level < -1e-5:
                raise ValueError(f"State of Charge {soc_level} is below 0.0")
            soc_level = 0
        validated_soc.append(soc_level)
    return validated_soc[0] if is_scalar else validated_soc

def populate_initial_status(source_model, target_model, timestep_minutes):
    '''
    Populates the initial status of generators and storage units in the target model
    based on the final status from the source model.

    Args:
        source_model: The model containing the final status from the previous period.
        target_model: The model to be initialized for the next period.
        timestep_minutes: The length of the timestep in minutes.

    Returns:
        None
    '''
    def update_status_sequence(current_binary, initial_status, timestep_minutes):
        '''
        Updates the status sequence of a generator or storage unit based on the current binary commitment and initial status.

        Args:
            current_binary: The current binary commitment status (1 for ON, 0 for OFF).
            initial_status: The initial status of the generator or storage unit.
            timestep_minutes: The length of the timestep in minutes.

        Returns:
            Updated status (positive for ON, negative for OFF).
        '''
        dt = timestep_minutes / 60
        prev_binary = 1 if initial_status > 0 else 0
        counter = abs(initial_status)
        if current_binary == prev_binary:
            counter = counter + dt
        else:
            counter = dt
        status = counter if current_binary == 1 else -counter
        return status

    # Update generator initial status and output
    for (_, source_gen_dict), (target_gen_name, target_gen_dict) in zip(
        source_model.elements(element_type='generator', generator_type='thermal'),
        target_model.elements(element_type='generator', generator_type='thermal')
    ):
        current_gen_commitment = source_gen_dict['commitment']["values"][-1]
        previous_gen_status = source_gen_dict['initial_status']
        gen_status = update_status_sequence(current_gen_commitment, previous_gen_status, timestep_minutes)
        target_gen_dict['initial_status'] = gen_status

        current_generation = source_gen_dict['pg']["values"][-1]
        target_gen_dict["initial_p_output"] = current_generation

        # Next, we test if the generator has sufficient ramp-down capacity to shut down from 
        # the initial status. If not, the shutdown_capacity is increased to that value
        fixed = target_gen_dict.get("fixed_commitment", None)
        if fixed is None or "values" not in fixed:
            continue
        fixed_vals = fixed["values"]
        first_off_idx = None
        for i, val in enumerate(fixed_vals):
            if int(round(val)) == 0:
                first_off_idx = i
                break
        if first_off_idx is None:
            continue
        ramp_down_per_period = target_gen_dict["ramp_down_60min"]/60 * timestep_minutes
        required_shutdown_capacity = current_generation - ramp_down_per_period * first_off_idx
        if required_shutdown_capacity > target_gen_dict["shutdown_capacity"]:
            target_gen_dict["shutdown_capacity"] = required_shutdown_capacity
            print(f"WARNING: At this period, generator {target_gen_name} has insufficient ramping to shut-off, increasing shutdown capacity to {required_shutdown_capacity} to prevent infeasibility")

    # Update storage initial state of charge and (for PHS) mode
    for (source_storage_name, source_storage_dict), (_, target_storage_dict) in zip(
        source_model.elements(element_type='storage'),
        target_model.elements(element_type='storage')
    ):
        current_storage_soc = source_storage_dict['state_of_charge']["values"][-1]
        target_storage_dict['initial_state_of_charge'] = soc_limit_validator(current_storage_soc)
        
        # Unified unit-level initial conditions
        target_storage_dict["initial_charge_mode"] = {}
        target_storage_dict["initial_discharge_mode"] = {}
        target_storage_dict["initial_charge_mw"] = {}
        target_storage_dict["initial_discharge_mw"] = {}

        num_units = int(source_storage_dict.get("num_units", target_storage_dict.get("num_units", 1)))

        for unit_num in range(num_units):
            unit_key = (source_storage_name, unit_num)

            current_charge_mode = source_storage_dict["Unit_ChargeMode"][unit_key]["values"][-1]
            current_discharge_mode = source_storage_dict["Unit_DischargeMode"][unit_key]["values"][-1]

            current_charge_mw = source_storage_dict["Unit_PowerCharge"][unit_key]["values"][-1]
            current_discharge_mw = source_storage_dict["Unit_PowerDischarge"][unit_key]["values"][-1]

            target_storage_dict["initial_charge_mode"][unit_num] = int(round(current_charge_mode))
            target_storage_dict["initial_discharge_mode"][unit_num] = int(round(current_discharge_mode))

            target_storage_dict["initial_charge_mw"][unit_num] = current_charge_mw
            target_storage_dict["initial_discharge_mw"][unit_num] = current_discharge_mw

def evaluate_system_costs_revenue(md_sol, md_DA_sol, evaluate_revenue=False, mode="single_period"):
    """
    Evaluates the total commitment, production costs, and revenues earned by generators and storage units from the market data solution.

    Args:
        md_sol: The market data solution object containing the results of the market simulation.
        md_DA_sol: The DA market data solution (used for reference if needed).

    Returns:
        Tuple: (commitment_costs, production_costs, storage_commitment_costs, storage_production_costs)
    """

    def _get_reserves_revenue(RT_lmp_series, DA_dict, RT_dict, DA_syst_dict, RT_syst_dict,
                             DA_area_dict, RT_area_dict, time_indices,
                             resolution, upward_reserves, downward_reserves):

        for product_name in upward_reserves + downward_reserves:
            revenues = []

            for t in time_indices:
                # --- DA ---
                DA_value = DA_dict.get(product_name + "_supplied", {}).get("values", [0]*(t+1))[t]
                DA_syst_price = DA_syst_dict.get(product_name + "_price", {}).get("values", [0]*(t+1))[t]
                DA_area_price = DA_area_dict.get(product_name + "_price", {}).get("values", [0]*(t+1))[t]

                # --- RT ---
                if mode == "single_period":
                    RT_value = RT_dict.get(product_name + "_supplied",{}).get("values",[0])[0]
                    RT_syst_price = RT_syst_dict.get(product_name + "_price",{}).get("values",[0])[0]
                    RT_area_price = RT_area_dict.get(product_name + "_price",{}).get("values",[0])[0]
                    deployment_val = RT_syst_dict.get(product_name + "_deployed",{}).get("values",[0])[0]
                else: # multi_hour
                    RT_value = RT_dict.get(product_name + "_supplied", {}).get("values", [0]*(t+1))[t]
                    RT_syst_price = RT_syst_dict.get(product_name + "_price", {}).get("values", [0]*(t+1))[t]
                    RT_area_price = RT_area_dict.get(product_name + "_price", {}).get("values", [0]*(t+1))[t]
                    deployment_val = RT_syst_dict.get(product_name + "_deployed", {}).get("values", [0]*(t+1))[t]

                DA_price = DA_syst_price + DA_area_price
                RT_price = RT_syst_price + RT_area_price

                capacity_revenue = (DA_value * DA_price + (RT_value - DA_value) * RT_price) * resolution / 60
                deployed_energy = deployment_val * RT_value * resolution / 60

                if product_name in upward_reserves:
                    revenues.append(capacity_revenue + deployed_energy * RT_lmp_series[rt_idx])
                else:
                    revenues.append(capacity_revenue - deployed_energy * RT_lmp_series[rt_idx])
            key = f"{product_name}_supplied"
            if key not in DA_dict and key not in RT_dict:
                continue
            RT_dict[f"{product_name}_revenue"] = _time_series_dict(revenues)

    # Determine time indices to evaluate based on mode
    if mode == "single_period":
        current_hour = datetime.strptime(md_sol.data["system"]["timestamp"][0], "%H:%M").hour
        time_indices = [current_hour]
    elif mode == "multi_hour":
        n = len(md_DA_sol.data["system"]["time_keys"])
        time_indices = list(range(n))
    else:
        raise ValueError("mode must be 'single_period' or 'multi_hour'")

    commitment_costs = 0
    production_costs = 0
    storage_costs = 0

    DA_system_dict = md_DA_sol.data["system"]
    RT_system_dict = md_sol.data["system"]
    rt_resolution = RT_system_dict["time_period_length_minutes"]

    for (_, DA_gen_dict), (_, RT_gen_dict) in zip(
        md_DA_sol.elements(element_type='generator'),
        md_sol.elements(element_type='generator')
    ):

        commitment_costs += sum(RT_gen_dict.get('commitment_cost', {}).get('values', [0]))
        production_costs += sum(RT_gen_dict['production_cost']["values"])

        if not evaluate_revenue:
            continue

        gen_bus = RT_gen_dict['bus']
        gen_area = RT_gen_dict['area']

        DA_area_dict = md_DA_sol.data["elements"]["area"].get(gen_area, {})
        RT_area_dict = md_sol.data["elements"]["area"].get(gen_area, {})

        DA_lmp_series = md_DA_sol.data["elements"]["bus"][gen_bus]["lmp"]["values"]
        RT_lmp_series = md_sol.data["elements"]["bus"][gen_bus]["lmp"]["values"]

        energy_revenues = []

        for t in time_indices:
            rt_idx = t if len(RT_lmp_series) > 1 else 0
            DA_lmp = DA_lmp_series[t]
            RT_lmp = RT_lmp_series[rt_idx]
            DA_power = DA_gen_dict["pg"]["values"][t]
            RT_power = RT_gen_dict["pg"]["values"][rt_idx]
            energy = (DA_lmp * DA_power + (RT_power - DA_power) * RT_lmp) * rt_resolution / 60
            energy_revenues.append(energy)

        RT_gen_dict["energy_revenue"] = _time_series_dict(energy_revenues)

        upward_reserves = ["regulation_up", "spinning_reserve", "non_spinning_reserve", "supplemental_reserve", "flexible_ramp_up"]
        downward_reserves = ["regulation_down", "flexible_ramp_down"]
        _get_reserves_revenue(
            RT_lmp_series,
            DA_gen_dict, RT_gen_dict,
            DA_system_dict, RT_system_dict,
            DA_area_dict, RT_area_dict,
            time_indices,
            rt_resolution,
            upward_reserves, downward_reserves
        )

    for (_, DA_storage_dict), (_, RT_storage_dict) in zip(
        md_DA_sol.elements(element_type='storage'),
        md_sol.elements(element_type='storage')
    ):

        storage_costs += sum(RT_storage_dict["operational_cost"]["values"])

        if not evaluate_revenue:
            continue

        bus = RT_storage_dict['bus']
        area = RT_storage_dict['area']

        DA_area_dict = md_DA_sol.data["elements"]["area"].get(area, {})
        RT_area_dict = md_sol.data["elements"]["area"].get(area, {})

        DA_lmp_series = md_DA_sol.data["elements"]["bus"][bus]["lmp"]["values"]
        RT_lmp_series = md_sol.data["elements"]["bus"][bus]["lmp"]["values"]

        energy_revenues = []

        for t in time_indices:
            rt_idx = t if len(RT_lmp_series) > 1 else 0
            DA_lmp = DA_lmp_series[t]
            RT_lmp = RT_lmp_series[rt_idx]
            DA_charge = DA_storage_dict["p_charge_only"]["values"][t]
            RT_charge = RT_storage_dict["p_charge_only"]["values"][rt_idx]
            DA_discharge = DA_storage_dict["p_discharge_only"]["values"][t]
            RT_discharge = RT_storage_dict["p_discharge_only"]["values"][rt_idx]
            DA_net = DA_discharge - DA_charge
            RT_net = RT_discharge - RT_charge
            energy = (DA_lmp * DA_net + (RT_net - DA_net) * RT_lmp) * rt_resolution / 60
            energy_revenues.append(energy)

        RT_storage_dict["energy_revenue"] = _time_series_dict(energy_revenues)

        _get_reserves_revenue(
            RT_lmp_series,
            DA_storage_dict, RT_storage_dict,
            DA_system_dict, RT_system_dict,
            DA_area_dict, RT_area_dict,
            time_indices,
            rt_resolution,
            upward_reserves, downward_reserves
        )

    return commitment_costs, production_costs + storage_costs

def evaluate_RT_resolution_SoC(pyomo_uc_model, ed_model):
    """
    Evaluates the state of charge (SoC) of storage units at the end of each Real-Time (RT) resolution period.

    Args:
        pyomo_uc_model: The Pyomo model containing the storage variables and params.
        ed_model: The egret ED data model containing the storage elements.

    Returns:
        None. Updates ed_model storage elements in-place with RT_SoC_requirement.
    """
    m = pyomo_uc_model

    timekey_length = len(ed_model.data["system"]["time_keys"])
    RT_timekeys = list(range(1, timekey_length + 1))
    RT_resolution = ed_model.data["system"]["time_period_length_minutes"]

    source_period_minutes = 60.0 * value(m.TimePeriodLengthHours)

    for s, storage_dict in ed_model.elements(element_type="storage"):

        SoC_Storage = _preallocated_list(RT_timekeys)

        for current_timekey in RT_timekeys:

            elapsed_total_minutes = current_timekey * RT_resolution

            # Source DA/UC period corresponding to this RT time
            t = int((elapsed_total_minutes - 1) // source_period_minutes) + 1

            # Elapsed time inside the source period
            elapsed_in_source_minutes = elapsed_total_minutes - (t - 1) * source_period_minutes

            RT_period_hours = elapsed_in_source_minutes / 60.0

            net_power_into_storage = 0.0

            for u in m.UnitsOfStorage[s]:

                net_power_into_storage += value(m.PowerCharge[s, u, t]) * value(m.ChargeEfficiency[s, u])
                net_power_into_storage -= value(m.PowerDischarge[s, u, t]) / value(m.DischargeEfficiency[s, u])

                if hasattr(m, "StorageReserve"):
                    for a in m.DownwardAncillaryServices:
                        if (s, u, a) in m.StorageReserveIndex:
                            net_power_into_storage += (value(m.ReserveDeploymentFactor[a, t])
                                * value(m.StorageReserve[s, u, a, t]) * value(m.ChargeEfficiency[s, u]))

                    for a in m.UpwardAncillaryServices:
                        if (s, u, a) in m.StorageReserveIndex:
                            net_power_into_storage -= (value(m.ReserveDeploymentFactor[a, t])
                                * value(m.StorageReserve[s, u, a, t]) / value(m.DischargeEfficiency[s, u]))

            if t == m.InitialTime:
                base_soc = value(m.InitialSocStorage[s])
            else:
                base_soc = (value(m.SocStorage[s, t - 1]) * value(m.RetentionRate[s]))

            SoC_Storage[current_timekey - 1] = base_soc + net_power_into_storage * RT_period_hours / value(m.EnergyCapacity[s])
            
        SoC_Storage_validated = soc_limit_validator(SoC_Storage)
        storage_dict["RT_SoC_requirement"] = _time_series_dict(SoC_Storage_validated)

def convert_to_copper_sheet(uc_model):
    """
    Converts the model to a copper sheet representation by removing all lines

    Args:
        uc_model: The model to be converted.
    """
    data = uc_model.data
    data["elements"]["branch"] = {}
    #keep only one bus and remove others
    first_bus_key = next(iter(data["elements"]["bus"]))
    data["elements"]["bus"] = {first_bus_key: data["elements"]["bus"][first_bus_key]}
    first_bus_area = data["elements"]["bus"][first_bus_key]["area"]
    first_bus_zone = data["elements"]["bus"][first_bus_key]["zone"]

    # Sum all p_load time-series values
    total_p_load_values = None
    for load_key, load_dict in data["elements"]["load"].items():
        p_values = load_dict["p_load"]["values"]

        if total_p_load_values is None:
            total_p_load_values = p_values.copy()
        else:
            total_p_load_values = [total + value for total, value in zip(total_p_load_values, p_values)]

    # Replace all loads with one aggregate load on bus 1
    data["elements"]["load"] = {
        first_bus_key: {
            "bus": first_bus_key,
            "area": first_bus_area,
            "zone": first_bus_zone,
            "p_load": {"data_type": "time_series", "values": total_p_load_values}}}
    
    #set bus of all generators and storage to the remining bus
    for (_, gen_dict) in uc_model.elements(element_type='generator'):
        gen_dict["bus"] = list(data["elements"]["bus"].keys())[0]
        gen_dict["area"] = first_bus_area
        gen_dict["zone"] = first_bus_zone
    for (_, storage_dict) in uc_model.elements(element_type='storage'):
        storage_dict["bus"] = list(data["elements"]["bus"].keys())[0]
        storage_dict["area"] = first_bus_area
        storage_dict["zone"] = first_bus_zone
    # remove all area level reserves
    data["elements"]["area"] = {}
    data["elements"]["zone"] = {}

class BESS_Degradation:
    """Battery energy storage system (BESS) degradation model.

    This class provides a degradation model for different cell chemistries 
    (e.g., LMO, LFP, NMC, NCA). It exposes helpers
    to evaluate stress factors for depth-of-discharge (DoD), state-of-charge
    (SOC), C-rate, and temperature, and to aggregate cycle-level degradation
    into a total capacity loss estimate.

    Attributes
    ----------
    cell_chemistry : str
        One of the supported chemistry strings ("LMO", "LFP", "NMC", "NCA").
    static_params : dict
        Chemistry-specific model parameters used by the stress factor
        functions and the total degradation calculation.
    """

    def __init__(self, cell_chemistry):
        """Initialize the degradation model for a given cell chemistry.

        Parameters
        ----------
        cell_chemistry : str
            Chemistry identifier. Supported values: "LMO", "LFP", "NMC",
            "NCA". The constructor sets chemistry-dependent parameters in
            `self.static_params` used by the stress factor functions.
        """
        # Example stress factor coefficients and references
        self.cell_chemistry = cell_chemistry
        self.static_params = {}
        self.static_params["SOC_ref"] =  0.5
        self.static_params["T_ref"] =  25
        self.static_params["DoD_ref"] =  1
        if cell_chemistry == "LMO":
            self.static_params["kD1"] = 1.4e5
            self.static_params["kD2"] = -0.501e-1
            self.static_params["kD3"] = -1.23e5
            self.static_params["ks"] = 1.04
            self.static_params["C_ref"] = 1.0
            self.static_params["kC"] = 0.1
            self.static_params["kT"] = 6.93e-2
            self.static_params["alpha_SEI"] =  0.0572
            self.static_params["beta_SEI"] = 121
            
        if cell_chemistry == "LFP":
            self.static_params["alpha_SEI"] =  0.001687
            self.static_params["beta_SEI"] = 189.68
            self.static_params["kD1"] = 3.1335e-5
            self.static_params["kD2"] = 0.4678
            self.static_params["kT1"] = -0.1126
            self.static_params["kT2"] = 0.5593
            self.static_params["kT3"] = -0.0605
            self.static_params["kC1"] = -1.051
            self.static_params["C_ref"] = 0.5

        if cell_chemistry == "NMC":
            self.static_params["alpha_SEI"] =  6.63728501e-02
            self.static_params["beta_SEI"] = 7.99233420e+02
            self.static_params["kD1"] = 4.09744125e-04
            self.static_params["kD2"] = 4.83030040e+00
            self.static_params["kD3"] = -1.67720426e-06
            self.static_params["kD4"] = 4.84632785e-01
            self.static_params["kT1"] = -0.0645748
            self.static_params["kC1"] = 0
            self.static_params["C_ref"] = 0.5 #doesnt matter
            
        if cell_chemistry == "NCA":
            self.static_params["alpha_SEI"] =  5.27276491e-02
            self.static_params["beta_SEI"] = 3.49791602e+02
            self.static_params["kD1"] = 3.61680962e-04
            self.static_params["kD2"] = 3.05101133
            self.static_params["kT1"] = 0
            self.static_params["kC1"] = -1.69336521
            self.static_params["kC2"] = 0.00191186
            self.static_params["kC3"] = 0.91492666
            self.static_params["C_ref"] = 1 
    
    def update_instance(self, soc_profile, c_rates, temp):
        """Update the instance with a new time-series dataset.

        Parameters
        ----------
        soc_profile : array-like
            Time series of state-of-charge values used for cycle counting.
        c_rates : array-like
            Time series of instantaneous C-rates corresponding to the SOC
            profile.
        temp : array-like
            Time series of cell temperatures (deg C) aligned with the
            SOC/C-rate time series.
        """

        self.soc_profile = soc_profile
        self.C_rates = c_rates
        self.T = temp
    
    def fDoD(self, DoD, cyc_cumsum):
        """Depth-of-discharge (DoD) stress factor.

        The functional form depends on `self.cell_chemistry`. It returns a
        multiplicative stress factor (scalar or array) to be combined with
        other factors (temperature, C-rate, SOC) when computing cycle
        degradation.

        Parameters
        ----------
        DoD : float or array-like
            Depth-of-discharge for each counted cycle (fraction or percent as
            used by the model inputs).
        cyc_cumsum : array-like
            Cumulative cycle counts up to each cycle - used by some
            chemistry-specific terms.

        Returns
        -------
        numpy.ndarray or float
            Stress factor(s) for the given DoD values.
        """
        if self.cell_chemistry == "LMO":
            return (self.static_params["kD1"] * (DoD+1e-20) **self.static_params["kD2"] + self.static_params["kD3"]) ** -1 
        if self.cell_chemistry == "LFP" or self.cell_chemistry == "NCA":
            return self.static_params["kD1"]*np.exp(self.static_params["kD2"]*(DoD-self.static_params["DoD_ref"]))
        if self.cell_chemistry == "NMC":
            return (self.static_params["kD1"]*np.exp(self.static_params["kD2"]*(DoD-self.static_params["DoD_ref"]))
                    + (self.static_params["kD3"]*(cyc_cumsum)**self.static_params["kD4"]) * (DoD - self.static_params["DoD_ref"]))

    def fs(self, SOC):
        """State-of-charge (SOC) stress factor.

        Currently implemented only for LMO chemistry. For LMO the factor is an
        exponential of the deviation from a reference SOC.

        Parameters
        ----------
        SOC : float or array-like
            Mean state-of-charge values for cycles.

        Returns
        -------
        numpy.ndarray or float
            SOC stress factor(s) for the provided SOC value(s), or None for
            unsupported chemistries.
        """
        if self.cell_chemistry == "LMO":
            return np.exp(self.static_params["ks"] * (SOC - self.static_params["SOC_ref"]))

    def fC(self, C, cyc_cumsum):
        """C-rate stress factor.

        The returned value models the increase in degradation rate with
        cycle C-rate. The exact functional form depends on `self.cell_chemistry`.

        Parameters
        ----------
        C : float or array-like
            Characteristic C-rate for each cycle (e.g., maximum C-rate in the
            cycle window).
        cyc_cumsum : array-like
            Cumulative cycle counts used by some chemistry-specific terms.

        Returns
        -------
        numpy.ndarray or float
            C-rate stress factor(s).
        """
        if self.cell_chemistry == "LFP" or self.cell_chemistry == "NMC":
            return np.exp(self.static_params["kC1"] * (C - self.static_params["C_ref"]))
        if self.cell_chemistry == "NCA":
            return (np.exp(self.static_params["kC1"] * (C - self.static_params["C_ref"]))+
                          self.static_params["kC2"]*(cyc_cumsum)**self.static_params["kC3"]* (C - self.static_params["C_ref"]))
        
    def fT(self, T, cyc_cumsum):
        """Temperature stress factor.

        Computes a multiplicative factor capturing the effect of average
        cycle temperature on degradation. Several chemistries include a
        cumulative-cycle-dependent contribution.

        Parameters
        ----------
        T : float or array-like
            Cycle-averaged temperatures in degrees Celsius.
        cyc_cumsum : array-like
            Cumulative cycle counts used by some chemistry-specific terms.

        Returns
        -------
        numpy.ndarray or float
            Temperature stress factor(s).
        """
        if self.cell_chemistry == "LMO": 
            return np.exp(self.static_params["kT"] * (T - self.static_params["T_ref"]) * (self.static_params["T_ref"] / T ))
        if self.cell_chemistry == "LFP":
            return np.exp(self.static_params["kT1"]*(T - self.static_params["T_ref"]) * (self.static_params["T_ref"] / T))  \
                + (self.static_params["kT2"]*(cyc_cumsum)**self.static_params["kT3"])*(T-self.static_params["T_ref"])*self.static_params["T_ref"]/T
        if self.cell_chemistry == "NMC" or self.cell_chemistry == "NCA":
            return np.exp(self.static_params["kT1"] * (T - self.static_params["T_ref"]) * (self.static_params["T_ref"] / T))
        
    def calculate_cycle_data(self):
        """Extract cycle-level features from the stored SOC/time-series.

        Uses the `rainflow` algorithm to extract cycle amplitudes (DoD),
        mean SOC, cycle counts and the corresponding cycle-averaged
        temperature and C-rate.

        Returns
        -------
        tuple
            A tuple (DoD, av_SoC, num_cycles, cycle_temp, C_cyc) where each
            element is a numpy array aligned by counted cycles.
        """

        dod = []
        av_SoC = []
        num_cycles = []
        cycle_temp = []
        C_cyc = []
        updated_C_rates = self.C_rates.copy()
        
        for cyc_ampl, mean_val, cyc_no, cyc_start_time, cyc_end_time in rainflow.extract_cycles(self.soc_profile): 
            dod.append(cyc_ampl)
            av_SoC.append(mean_val)
            num_cycles.append(cyc_no)
            cycle_temp.append(np.mean(self.T[cyc_start_time:cyc_end_time]))
            C_cyc.append(np.max(self.C_rates[cyc_start_time:cyc_end_time]))

        for n, c_rate in enumerate(C_cyc):
            if c_rate == 0:
                C_cyc[n] = self.static_params["C_ref"] #so that for charing and regulation has no effect on discharge C-rate stres factor

        return (np.array(dod),np.array(av_SoC),np.array(num_cycles),np.array(cycle_temp),np.array(C_cyc))

    def calculate_cycle_degradation(self):
        """Compute accumulated cycle-driven degradation metric.

        This function computes stress factors for all counted cycles and
        aggregates them into a single scalar `degradation` measure which is
        then used by `calculate_total_degradation` to estimate capacity loss.

        Returns
        -------
        float
            Aggregated degradation metric (unitless) proportional to
            accumulated damage.
        """

        DoD,av_SoC,num_cycles,cycle_temp,C_cyc = self.calculate_cycle_data()
        self.num_cycles = num_cycles #To calculate EFC later on
        cumulative_cycles = np.cumsum(num_cycles)
        fDoD_values = self.fDoD(DoD,cumulative_cycles)
        fs_values = self.fs(av_SoC)
        fT_values = self.fT(cycle_temp,cumulative_cycles)
        fC_values = self.fC(C_cyc,cumulative_cycles)
        if self.cell_chemistry == "LMO":
            degradation = np.sum(fDoD_values * fs_values * fT_values * num_cycles)
        else:
            degradation = np.sum(fDoD_values * fT_values * fC_values * num_cycles)
        return degradation

    def calculate_total_degradation(self):
        """Compute total capacity loss L from the aggregated cycle damage.

        This applies a chemistry-specific SEI-based combination of exponential
        decays to convert the aggregated cycle degradation metric into a
        predicted capacity loss fraction `self.L`.
        """

        fd = self.calculate_cycle_degradation()
        self.L = 1 - self.static_params["alpha_SEI"] * np.exp(-self.static_params["beta_SEI"] * fd) - (1 - self.static_params["alpha_SEI"]) * np.exp(-fd)

def evaluate_degradation(reference_model, RT_results, scope = "DA"):
    """
    Evaluates the degradation of BESS units based on their charge and discharge cycles.

    Args:
        reference_model: The egret model containing the storage variables and params.
        RT_results: A dictionary containing the Real-Time market results."""
    
    for storage_id, storage_dict in reference_model.elements(element_type='storage'):
        if storage_dict["storage_type"] != "BESS":
            continue
        storage_rated_cap = storage_dict['energy_capacity']
        chemistry = ["LMO","LFP","NMC","NCA"]
        for chemistry_option in chemistry:
            soc_values = []
            discharge_C_rates = []
            deg_obj = BESS_Degradation(chemistry_option)
            for day in RT_results.keys():
                if scope == "DA":
                    time_keys = np.linspace(0, len(RT_results[day].data["system"]["time_keys"]) - 1, len(RT_results[day].data["system"]["time_keys"])).astype(int)
                    da_deg_list = []
                else:
                    time_keys = RT_results[day].keys()
                for ts in time_keys:
                    if scope == "DA":
                        storage_md = RT_results[day].data['elements']['storage'][storage_id]
                        soc = storage_md['state_of_charge']["values"][ts]
                        discharge_power = storage_md['p_discharge']["values"][ts]
                    else:
                        storage_md = RT_results[day][ts].data['elements']['storage'][storage_id]
                        soc = storage_md['state_of_charge']["values"][0]
                        discharge_power = storage_md['p_discharge']["values"][0]
                    soc_values.append(soc)
                    discharge_C_rates.append(discharge_power / storage_rated_cap)
                    deg_obj.update_instance(soc_values, discharge_C_rates, [25]*len(soc_values))
                    deg_obj.calculate_total_degradation()
                    if scope == "RT":
                        storage_md[f"capacity_after_degradation_{chemistry_option}"] = _time_series_dict([storage_dict['energy_capacity'] * (1- deg_obj.L)])
                    else:
                        da_deg_list.append(storage_dict['energy_capacity'] * (1- deg_obj.L))
                if scope == "DA":
                    storage_md[f"capacity_after_degradation_{chemistry_option}"] = _time_series_dict(da_deg_list)

def dispatch_storage_schedule_netload_pyomo(
    data,
    start_hour,
    horizon_hours=None,
    storage_ids=None,
    initial_soc=None,
    terminal_soc="initial",
    solver_name="cplex",
    solver_options=None,
    write_to_data=True,
    enforce_thermal_pmin=False,
    load_shed_penalty=10000.0,
    renewable_curtailment_penalty=1.0,
    cycling_penalty=1e-4,
    total_periods=None,
):
    """
    Solve a cheap deterministic net-load-based storage scheduling LP.

    This is a copperplate formulation. It ignores the network and uses one
    system-wide power balance:

        sum_g pg[g,t]
        + sum_s discharge[s,t]
        - sum_s charge[s,t]
        + shed[t]
        - curt[t]
        == total_load[t] - total_renewable_availability[t]

    It writes the resulting storage SOC schedule into:

        data["elements"]["storage"][sid]["state_of_charge"]["values"]

    Parameters
    ----------
    data : dict
        Model data dictionary.
    start_hour : int
        1-based starting hour.
    horizon_hours : int or None
        Optimization horizon. If None, uses total_periods.
    storage_ids : list[str] or None
        Storage devices to schedule. If None, all in-service storage devices.
    initial_soc : float, dict, or None
        Initial SOC fraction. If None, uses previous state_of_charge value if
        available, else initial_state_of_charge, else 0.5.
    terminal_soc : "initial", float, dict, or None
        Terminal SOC target. If "initial", final SOC equals initial SOC.
    solver_name : str
        Pyomo solver name.
    solver_options : dict or None
        Solver options.
    write_to_data : bool
        If True, write SOC results into data.
    enforce_thermal_pmin : bool
        If True, thermal generators have lower bound p_min. If False, lower
        bound is zero.
    load_shed_penalty : float
        Penalty for unmet load.
    renewable_curtailment_penalty : float
        Penalty for curtailing renewable availability.
    cycling_penalty : float
        Small penalty on storage charge/discharge.
    total_periods : int or None
        Total time-series length. If None, inferred from data.

    Returns
    -------
    dict
        Mapping storage id -> optimized SOC list over the horizon.
    """

    import pyomo.environ as pyo

    elements = data.get("elements", {})

    gen_elements = elements.get("generator", {})
    load_elements = elements.get("load", {})
    storage_elements = elements.get("storage", {})

    # ------------------------------------------------------------
    # Helper functions
    # ------------------------------------------------------------
    def is_ts(obj):
        return (
            isinstance(obj, dict)
            and obj.get("data_type") == "time_series"
            and isinstance(obj.get("values"), list)
        )

    def infer_total_periods():
        system = data.get("system", {})

        for key in ["time_periods", "num_time_periods", "n_time_periods"]:
            if key in system:
                return int(system[key])

        for element_group in elements.values():
            if not isinstance(element_group, dict):
                continue

            for _, element_data in element_group.items():
                if not isinstance(element_data, dict):
                    continue

                for _, val in element_data.items():
                    if is_ts(val):
                        return len(val["values"])

        raise ValueError(
            "Could not infer total_periods. Pass total_periods explicitly "
            "or include data['system']['time_periods']."
        )

    def value_at(obj, full_idx):
        if is_ts(obj):
            vals = obj["values"]
            val = vals[full_idx % len(vals)]
            if val is None:
                raise ValueError(
                    f"Encountered None in time series at index {full_idx % len(vals)}."
                )
            return float(val)

        if obj is None:
            return 0.0

        return float(obj)

    def get_time_step_hours():
        system = data.get("system", {})
        if "time_period_length_minutes" in system:
            return float(system["time_period_length_minutes"]) / 60.0
        if "time_period_length_hours" in system:
            return float(system["time_period_length_hours"])
        return 1.0

    def get_gen_cost(g):
        """
        Crude linear marginal cost.

        If p_fuel is a fuel_curve, use secant heat-rate slope times fuel_cost.
        Otherwise use fuel_cost directly.
        """
        gd = gen_elements[g]
        fuel_cost = float(gd.get("fuel_cost", 1.0))

        pf = gd.get("p_fuel")

        if is_ts(pf):
            return fuel_cost

        if isinstance(pf, dict) and pf.get("data_type") == "fuel_curve":
            vals = pf.get("values", [])
            if len(vals) >= 2:
                p1, h1 = vals[0]
                p2, h2 = vals[-1]

                p1 = float(p1)
                h1 = float(h1)
                p2 = float(p2)
                h2 = float(h2)

                if abs(p2 - p1) > 1e-9:
                    heat_slope = (h2 - h1) / (p2 - p1)
                    return fuel_cost * heat_slope

        return fuel_cost

    def get_initial_soc_from_data(sid, default_value):
        sd = storage_elements[sid]
        soc_obj = sd.get("state_of_charge", None)

        if is_ts(soc_obj):
            vals = soc_obj.get("values", [])
            if len(vals) > 0:
                prev_idx = (start_idx - 1) % len(vals)
                val = vals[prev_idx]
                if val is not None:
                    try:
                        return float(val)
                    except Exception:
                        pass

        return float(default_value)

    # ------------------------------------------------------------
    # Time handling
    # ------------------------------------------------------------
    if total_periods is None:
        total_periods = infer_total_periods()
    else:
        total_periods = int(total_periods)

    if horizon_hours is None:
        horizon_hours = total_periods
    else:
        horizon_hours = int(horizon_hours)

    start_idx = int(start_hour) - 1
    if start_idx < 0 or start_idx >= total_periods:
        raise ValueError(f"start_hour must be between 1 and {total_periods}.")

    Tset = list(range(horizon_hours))
    dt = get_time_step_hours()

    # ------------------------------------------------------------
    # Classify generators
    # ------------------------------------------------------------
    thermal_gens = []
    renewable_gens = []

    for g, gd in gen_elements.items():
        if not gd.get("in_service", True):
            continue

        g = str(g)

        gtype = str(gd.get("generator_type", "")).lower()
        fuel = str(gd.get("fuel", "")).lower()
        category = str(gd.get("category", "")).lower()

        is_renewable = gtype == "renewable"
        is_solar_or_wind = (
            "solar" in fuel
            or "solar" in category
            or "pv" in category
            or "wind" in fuel
            or "wind" in category
        )

        if is_renewable or is_solar_or_wind:
            renewable_gens.append(g)
        elif gtype == "thermal":
            thermal_gens.append(g)

    # ------------------------------------------------------------
    # Storage set
    # ------------------------------------------------------------
    if storage_ids is None:
        storage_ids = [
            str(s)
            for s, sd in storage_elements.items()
            if sd.get("in_service", True)
        ]
    else:
        storage_ids = [str(s) for s in storage_ids]

    if len(storage_ids) == 0:
        raise ValueError("No storage devices selected.")

    # ------------------------------------------------------------
    # Build aggregate load and renewable availability
    # ------------------------------------------------------------
    total_load = {}
    total_renewable_avail = {}
    net_load = {}

    for t in Tset:
        full_idx = (start_idx + t) % total_periods

        total_load[t] = 0.0
        for l, ld in load_elements.items():
            if not ld.get("in_service", True):
                continue
            total_load[t] += value_at(ld.get("p_load", 0.0), full_idx)

        total_renewable_avail[t] = 0.0
        for r in renewable_gens:
            gd = gen_elements[r]
            total_renewable_avail[t] += value_at(gd.get("p_max", 0.0), full_idx)

        net_load[t] = total_load[t] - total_renewable_avail[t]

    # ------------------------------------------------------------
    # Thermal generator parameters
    # ------------------------------------------------------------
    gen_pmin = {}
    gen_pmax = {}
    gen_cost = {}

    for g in thermal_gens:
        gd = gen_elements[g]
        gen_cost[g] = get_gen_cost(g)

        for t in Tset:
            full_idx = (start_idx + t) % total_periods

            if enforce_thermal_pmin:
                gen_pmin[g, t] = value_at(gd.get("p_min", 0.0), full_idx)
            else:
                gen_pmin[g, t] = 0.0

            gen_pmax[g, t] = value_at(gd.get("p_max", 0.0), full_idx)

    # ------------------------------------------------------------
    # Storage parameters
    # ------------------------------------------------------------
    e_cap = {}
    p_charge_max = {}
    p_discharge_max = {}
    eta_charge = {}
    eta_discharge = {}
    soc_min = {}
    soc_max = {}
    soc_initial = {}
    soc_terminal = {}

    for sid in storage_ids:
        sd = storage_elements[sid]

        e_cap[sid] = float(sd["rated_energy_capacity"])
        p_charge_max[sid] = float(sd.get("max_charge_rate", 0.0))
        p_discharge_max[sid] = float(sd.get("max_discharge_rate", 0.0))
        eta_charge[sid] = float(sd.get("charge_efficiency", 1.0))
        eta_discharge[sid] = float(sd.get("discharge_efficiency", 1.0))
        soc_min[sid] = float(sd.get("minimum_state_of_charge", 0.0))
        soc_max[sid] = float(sd.get("maximum_state_of_charge", 1.0))

        if e_cap[sid] <= 0.0:
            raise ValueError(f"Storage device {sid} has nonpositive energy_capacity.")

        if initial_soc is None:
            default_soc = float(sd.get("initial_state_of_charge", 0.5))
            soc_initial[sid] = get_initial_soc_from_data(sid, default_soc)
        elif isinstance(initial_soc, dict):
            soc_initial[sid] = float(initial_soc[sid])
        else:
            soc_initial[sid] = float(initial_soc)

        if terminal_soc == "initial":
            soc_terminal[sid] = soc_initial[sid]
        elif terminal_soc is None:
            soc_terminal[sid] = None
        elif isinstance(terminal_soc, dict):
            soc_terminal[sid] = float(terminal_soc[sid])
        else:
            soc_terminal[sid] = float(terminal_soc)

    # ------------------------------------------------------------
    # Build Pyomo model
    # ------------------------------------------------------------
    m = pyo.ConcreteModel()

    m.T = pyo.Set(initialize=Tset, ordered=True)
    m.G = pyo.Set(initialize=thermal_gens, ordered=True)
    m.S = pyo.Set(initialize=storage_ids, ordered=True)

    # Storage variables
    m.soc = pyo.Var(
        m.S,
        m.T,
        bounds=lambda m, s, t: (soc_min[s], soc_max[s]),
    )

    m.charge = pyo.Var(
        m.S,
        m.T,
        bounds=lambda m, s, t: (0.0, p_charge_max[s]),
    )

    m.discharge = pyo.Var(
        m.S,
        m.T,
        bounds=lambda m, s, t: (0.0, p_discharge_max[s]),
    )

    # Thermal dispatch
    m.pg = pyo.Var(
        m.G,
        m.T,
        bounds=lambda m, g, t: (gen_pmin[g, t], gen_pmax[g, t]),
    )

    # System-level slack variables
    m.shed = pyo.Var(
        m.T,
        within=pyo.NonNegativeReals,
    )

    m.curt = pyo.Var(
        m.T,
        within=pyo.NonNegativeReals,
    )

    # ------------------------------------------------------------
    # Storage dynamics
    # ------------------------------------------------------------
    def storage_balance_rule(m, s, t):
        if t == 0:
            prev_soc = soc_initial[s]
        else:
            prev_soc = m.soc[s, t - 1]

        return (
            m.soc[s, t]
            ==
            prev_soc
            + eta_charge[s] * m.charge[s, t] * dt / e_cap[s]
            - m.discharge[s, t] * dt / (eta_discharge[s] * e_cap[s])
        )

    m.storage_balance = pyo.Constraint(m.S, m.T, rule=storage_balance_rule)

    def terminal_soc_rule(m, s):
        if soc_terminal[s] is None:
            return pyo.Constraint.Skip
        return m.soc[s, horizon_hours - 1] == soc_terminal[s]

    m.terminal_soc = pyo.Constraint(m.S, rule=terminal_soc_rule)

    # ------------------------------------------------------------
    # Net-load balance
    # ------------------------------------------------------------
    def net_load_balance_rule(m, t):
        thermal_generation = sum(m.pg[g, t] for g in m.G)

        storage_injection = sum(
            m.discharge[s, t] - m.charge[s, t]
            for s in m.S
        )

        return (
            thermal_generation
            + storage_injection
            + m.shed[t]
            - m.curt[t]
            ==
            net_load[t]
        )

    m.net_load_balance = pyo.Constraint(m.T, rule=net_load_balance_rule)

    # Optional physical upper bounds for shed and curtailment.
    # These prevent arbitrarily weird slack behavior.
    def shed_bound_rule(m, t):
        return m.shed[t] <= max(total_load[t], 0.0)

    m.shed_bound = pyo.Constraint(m.T, rule=shed_bound_rule)

    def curt_bound_rule(m, t):
        return m.curt[t] <= max(total_renewable_avail[t], 0.0)

    m.curt_bound = pyo.Constraint(m.T, rule=curt_bound_rule)

    # ------------------------------------------------------------
    # Objective
    # ------------------------------------------------------------
    def objective_rule(m):
        generation_cost = sum(
            gen_cost[g] * m.pg[g, t]
            for g in m.G
            for t in m.T
        )

        shed_cost = sum(
            load_shed_penalty * m.shed[t]
            for t in m.T
        )

        curtailment_cost = sum(
            renewable_curtailment_penalty * m.curt[t]
            for t in m.T
        )

        storage_cycling_cost = cycling_penalty * sum(
            m.charge[s, t] + m.discharge[s, t]
            for s in m.S
            for t in m.T
        )

        return (
            generation_cost
            + shed_cost
            + curtailment_cost
            + storage_cycling_cost
        )

    m.obj = pyo.Objective(rule=objective_rule, sense=pyo.minimize)

    # ------------------------------------------------------------
    # Solve
    # ------------------------------------------------------------
    solver = pyo.SolverFactory(solver_name)

    if solver_options is not None:
        for key, val in solver_options.items():
            solver.options[key] = val

    results = solver.solve(m, tee=True)

    termination = results.solver.termination_condition

    acceptable = {
        pyo.TerminationCondition.optimal,
        pyo.TerminationCondition.locallyOptimal,
    }

    if termination not in acceptable:
        raise RuntimeError(
            f"Net-load storage scheduling LP did not solve optimally. "
            f"Termination condition: {termination}"
        )

    # ------------------------------------------------------------
    # Extract SOC
    # ------------------------------------------------------------
    soc_by_storage = {}

    for sid in storage_ids:
        soc_by_storage[sid] = [
            float(pyo.value(m.soc[sid, t]))
            for t in Tset
        ]

    # ------------------------------------------------------------
    # Write SOC back into original data
    # ------------------------------------------------------------
    if write_to_data:
        for sid in storage_ids:
            storage_dict = storage_elements[sid]

            if "state_of_charge" not in storage_dict:
                storage_dict["state_of_charge"] = {
                    "data_type": "time_series",
                    "values": [None for _ in range(total_periods)],
                }

            if not isinstance(storage_dict["state_of_charge"], dict):
                storage_dict["state_of_charge"] = {
                    "data_type": "time_series",
                    "values": [None for _ in range(total_periods)],
                }

            storage_dict["state_of_charge"]["data_type"] = "time_series"

            if "values" not in storage_dict["state_of_charge"]:
                storage_dict["state_of_charge"]["values"] = [
                    None for _ in range(total_periods)
                ]

            if len(storage_dict["state_of_charge"]["values"]) != total_periods:
                storage_dict["state_of_charge"]["values"] = [
                    None for _ in range(total_periods)
                ]

            soc_vals = soc_by_storage[sid]

            for t, soc in enumerate(soc_vals):
                full_idx = (start_idx + t) % total_periods
                storage_dict["state_of_charge"]["values"][full_idx] = soc

    return data