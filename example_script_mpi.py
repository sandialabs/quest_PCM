#from mpi4py import MPI

import logging
import os
import yaml

from egret.common.log import logger as egret_logger
from pcm.data_manager.data_main import DataManager
from pcm.market_manager.market_main import MarketSimulator
from pcm.result_manager.result_main import ResultManager


def update_config(config):
    """
    Update PCM config for this run.
    """
    config.update({
        "start_date": "01/01/2045",
        "end_date": "01/01/2045",
        "DA_to_copper_sheet": True,
        "solver": "cplex",

        # Add this if your PCM/Egret modification reads this option
        # and passes it to CPLEX as threads=1.
        "solver_threads": 1,

        "Regulation Up": None,
        "Regulation Down": None,
        "Spinning Reserve": None,
        "Flexible Ramp Up": None,
        "Flexible Ramp Down": None,
        "solve_ESS_scheduling_problem": True,
        "storage_scheduling_horizon": 168,
        "CopperSheet_for_storage_scheduling": False,
        "plot_storage_details": True,
    })

    return config


def run_case(main_data_path, rank):
    """
    Run one PCM scenario.
    """
    scenario_name = os.path.basename(os.path.normpath(main_data_path))

    print(f"[rank {rank}] Starting scenario: {scenario_name}", flush=True)

    yaml_path = os.path.join(main_data_path, "input.yaml")

    with open(yaml_path, "r") as f:
        config = yaml.safe_load(f)

    config = update_config(config)

    # Option A: overwrite each scenario's own input.yaml.
    # This is safe here because each scenario directory is assigned to only one rank.
    with open(yaml_path, "w") as f:
        yaml.safe_dump(config, f, sort_keys=False, default_flow_style=False)

    input_manager = DataManager(main_data_path, yaml_path)
    input_manager.export_input_json()

    simulator = MarketSimulator(input_manager)
    simulator.create_DA_RT_models()
    simulator.simulate_market()

    # Important: use scenario-specific results directory.
    result_path = os.path.join("Results", scenario_name)
    os.makedirs(result_path, exist_ok=True)

    result_processor = ResultManager(simulator, result_path)
    result_processor.export_results()

    print(f"[rank {rank}] Finished scenario: {scenario_name}", flush=True)


def main():
    egret_logger.setLevel(logging.ERROR)

    comm = MPI.COMM_WORLD
    rank = comm.Get_rank()
    size = comm.Get_size()

    main_data_paths = [
        "Data/R0_NoLDES",
        "Data/R1_cheapMDME",
        "Data/R2_LDLEwins",
        "Data/R3_boundary",
        "Data/R4_SHDEadv",
        "Data/R5_expensive",
        "Data/R6_bothfree",
    ]

    # Static distribution:
    # rank 0 gets cases 0, size, 2*size, ...
    # rank 1 gets cases 1, size+1, 2*size+1, ...
    my_cases = [
        path for i, path in enumerate(main_data_paths)
        if i % size == rank
    ]

    if len(my_cases) == 0:
        print(f"[rank {rank}] No cases assigned.", flush=True)

    for main_data_path in my_cases:
        run_case(main_data_path, rank)

    comm.Barrier()

    if rank == 0:
        print("All scenarios completed.", flush=True)


if __name__ == "__main__":
    main()