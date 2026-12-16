import logging
import os
import yaml
from egret.common.log import logger as egret_logger
from pcm.data_manager.data_main import DataManager
from pcm.market_manager.market_main import MarketSimulator
from pcm.result_manager.result_main import ResultManager# %%

egret_logger.setLevel(logging.ERROR)

main_data_paths = ["Data/R0_NoLDES"]

for main_data_path in main_data_paths:
    yaml_path = os.path.join(main_data_path, "input_pcm.yaml")

    with open(yaml_path, "r") as f:
        config = yaml.safe_load(f)

    # 2. Update parameters
    config.update({
        "DA_to_copper_sheet": True,
        "solver": "cplex",
        "Regulation Up": None,
        "Regulation Down": None,
        "Spinning Reserve": None,
        "Flexible Ramp Up": None,
        "Flexible Ramp Down": None,
        "solve_ESS_scheduling_problem": True,
        "storage_scheduling_horizon": 8760,
        "CopperSheet_for_storage_scheduling":False,
        "plot_storage_details": True
    })

    with open(yaml_path, "w") as f:
        yaml.safe_dump(config, f, sort_keys=False, default_flow_style=False)

    input_manager = DataManager(main_data_path, yaml_path)
    input_manager.export_input_json()

    simulator = MarketSimulator(input_manager)
    simulator.create_DA_RT_models()
    simulator.simulate_market() 

    result_path = "Results/"
    result_processor = ResultManager(simulator, result_path)
    result_processor.export_results()
