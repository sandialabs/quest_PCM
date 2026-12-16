"""
Module for applying custom decorators to EGRET models.

This module modifies EGRET's behavior to handle additional storage types like PHS and BESS.
"""
import egret
from pyomo.environ import *
import sys
import importlib
# ===========================
# Helper Functions for a decorator
# ===========================
def _preallocated_list(other_iter):
    """Create a preallocated list."""
    return [0.0 for _ in other_iter]

def _time_series_dict(values):
    """Create a time series dictionary."""
    return {'data_type': 'time_series', 'values': values}

def _populate_storage_dicts(storage, data_time_periods, baseMVA_val, model):
    '''Populate storage dictionaries with time series data from the pyomo model.'''
    time_series_keys = [
                "regulation_up_supplied", "regulation_down_supplied", "spinning_reserve_supplied", 
                "non_spinning_reserve_supplied", "supplemental_reserve_supplied",
                "flexible_ramp_up_supplied", "flexible_ramp_down_supplied",
                "soc_mismatch_DA", "p_charge_only", "p_discharge_only"
            ]
    for s, s_dict in storage.items():
        # Build time series for each key
        time_series_dicts = {key: _preallocated_list(data_time_periods) for key in time_series_keys}    
        for dt, mt in enumerate(model.TimePeriods):
            time_series_dicts["soc_mismatch_DA"][dt] = value(model.soc_slack[s, mt]) 

            time_series_dicts["p_charge_only"][dt] = value(getattr(model, "TotalPowerCharge")[s, mt]) * baseMVA_val
            time_series_dicts["p_discharge_only"][dt] = value(getattr(model, "TotalPowerDischarge")[s, mt]) * baseMVA_val
            time_series_dicts["regulation_up_supplied"][dt] = value(model.OutputStorage_RegUP[s, mt]) * baseMVA_val
            time_series_dicts["regulation_down_supplied"][dt] = value(model.InputStorage_RegDOWN[s, mt]) * baseMVA_val
            time_series_dicts["spinning_reserve_supplied"][dt] = value(model.OutputStorage_SP[s, mt]) * baseMVA_val
            time_series_dicts["non_spinning_reserve_supplied"][dt] = value(model.OutputStorage_NSP[s, mt]) * baseMVA_val
            time_series_dicts["supplemental_reserve_supplied"][dt] = value(model.OutputStorage_SUPP[s, mt]) * baseMVA_val
            time_series_dicts["flexible_ramp_up_supplied"][dt] = value(model.OutputStorage_FlexUP[s, mt]) * baseMVA_val
            time_series_dicts["flexible_ramp_down_supplied"][dt] = value(model.InputStorage_FlexDOWN[s, mt]) * baseMVA_val
        # Assign time series dictionaries to storage
        for key, values in time_series_dicts.items():
            s_dict[key] = _time_series_dict(values)

        s_dict["Unit_ChargeMode"] = {}
        s_dict["Unit_DischargeMode"] = {}
        s_dict["Unit_ChargeStart"] = {}
        s_dict["Unit_DischargeStart"] = {}
        s_dict["Unit_PowerCharge"] = {}
        s_dict["Unit_PowerDischarge"] = {}

        for u in model.UnitsOfStorage[s]:

            unit_keys = ["Unit_ChargeMode", "Unit_DischargeMode", "Unit_ChargeStart", "Unit_DischargeStart", "Unit_PowerCharge", "Unit_PowerDischarge"]

            unit_dicts = {key: _preallocated_list(data_time_periods) for key in unit_keys}

            for dt, mt in enumerate(model.TimePeriods):

                unit_dicts["Unit_ChargeMode"][dt] = int(round(value(model.UnitChargeMode[s, u, mt])))
                unit_dicts["Unit_DischargeMode"][dt] = int(round(value(model.UnitDischargeMode[s, u, mt])))
                unit_dicts["Unit_ChargeStart"][dt] = value(model.UnitChargeStartup[s, u, mt])
                unit_dicts["Unit_DischargeStart"][dt] = value(model.UnitDischargeStartup[s, u, mt])
                unit_dicts["Unit_PowerCharge"][dt] = (value(model.PowerCharge[s, u, mt]) * baseMVA_val)
                unit_dicts["Unit_PowerDischarge"][dt] = (value(model.PowerDischarge[s, u, mt]) * baseMVA_val)

            for key, values in unit_dicts.items():
                s_dict[key][s, u] = _time_series_dict(values)
# ===========================
# EGRET Decorators
# ===========================
def modify_generator(original_func):
    """Decorator to modify the binary variable generator."""
    def wrapper(*args, **kwargs):
        yield from original_func(*args, **kwargs)  # Unpack args properly
        obj = args[0]  # Assuming the first argument holds the attributes
        
        yield obj.UnitChargeMode
        yield obj.UnitDischargeMode
        
    return wrapper

def modify_generator2(original_func):
    """Decorator to modify the UC results saving function."""
    def wrapper(*args, **kwargs):
        model = args[0]  # Unpack both expected arguments
        md = model.model_data
        storage = dict(md.elements(element_type='storage'))
        data_time_periods = md.data['system']['time_keys']
        baseMVA_val = md.data['system']['baseMVA']
        _populate_storage_dicts(storage, data_time_periods, baseMVA_val, model)
        return original_func(model, **kwargs)
    return wrapper
# ===========================
# Apply Decorators
# ===========================
def apply_egret_decorators():
    """Apply custom decorators to EGRET."""
    # Replace module
    old_module_name = "egret.model_library.unit_commitment.services"
    new_module = importlib.import_module("pcm.storage_manager.storage_main")
    sys.modules[old_module_name] = new_module
    # Apply first decorator
    from egret.common.lazy_ptdf_utils import _binary_var_generator
    egret.common.lazy_ptdf_utils._binary_var_generator = modify_generator(_binary_var_generator)
    # Apply second decorator
    from egret.models.unit_commitment import _save_uc_results as original_uc_result_module
    egret.models.unit_commitment._save_uc_results = modify_generator2(original_uc_result_module)
    # After applying decorators, import necessary modules from EGRET
    from egret.models.unit_commitment import create_tight_unit_commitment_model, _solve_unit_commitment, _save_uc_results
    #from egret.models.unit_commitment import uc_model_generator
    return create_tight_unit_commitment_model, _solve_unit_commitment, _save_uc_results