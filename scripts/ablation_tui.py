import os
import asyncio
import csv
from textual.app import App, ComposeResult
from textual.widgets import Header, Footer, DataTable, Log, Button, Label, OptionList
from textual.containers import Horizontal, Vertical
from textual.widgets.option_list import Option
from textual import work

class AblationTUI(App):
    """A Textual App to run and monitor ablation studies."""
    
    CSS = """
    #left-pane {
        width: 30%;
        height: 100%;
        border-right: solid green;
    }
    #right-pane {
        width: 70%;
        height: 100%;
    }
    DataTable {
        height: 60%;
        border-bottom: solid green;
    }
    Log {
        height: 40%;
    }
    Button {
        margin: 1;
        width: 100%;
    }
    """
    
    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal():
            with Vertical(id="left-pane"):
                yield Label("Select Config:")
                yield OptionList(id="config-list")
                yield Button("Start Ablation", id="start-btn", variant="success")
                yield Button("Quit", id="quit-btn", variant="error")
            with Vertical(id="right-pane"):
                yield DataTable(id="results-table")
                yield Log(id="log-output")
        yield Footer()
        
    def on_mount(self) -> None:
        # Setup table
        table = self.query_one(DataTable)
        table.add_columns("Run", "MBPS", "Workers", "Rust_Thd", "XGB_Thd", "Batch", "Flows", "Flow_F/s", "Latency(ms)", "Pred_P/s")
        
        # Load configs
        config_dir = "ablation_configs"
        config_list = self.query_one(OptionList)
        if os.path.exists(config_dir):
            for file in os.listdir(config_dir):
                if file.endswith(".env"):
                    config_list.add_option(Option(file, id=file))
                    
    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "quit-btn":
            self.exit()
        elif event.button.id == "start-btn":
            config_list = self.query_one(OptionList)
            if config_list.highlighted is not None:
                config_file = config_list.get_option_at_index(config_list.highlighted).id
                self.run_ablation(config_file)
                
    @work(exclusive=True, thread=True)
    def run_ablation(self, config_file: str) -> None:
        log = self.query_one(Log)
        table = self.query_one(DataTable)
        
        self.call_from_thread(log.clear)
        self.call_from_thread(table.clear)
        self.call_from_thread(log.write_line, f"Starting ablation with config: {config_file}")
        
        target_pcap = "scan_aggressive"
        dataset = "mqtt-iot"
        config_path = f"ablation_configs/{config_file}"
        
        # Derive CSV path based on run_ablation_study.sh logic
        config_name = config_file.replace(".env", "")
        out_csv = f"output/results_ablation/{config_name}/summary_results.csv"
        
        import subprocess
        process = subprocess.Popen(
            ["./scripts/run_ablation_study.sh", config_path, target_pcap, dataset],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True
        )
        
        last_csv_line_read = 0
        
        for line in process.stdout:
            self.call_from_thread(log.write_line, line.strip())
            
            # Check for saved result
            if "Saved: " in line:
                if os.path.exists(out_csv):
                    with open(out_csv, 'r') as f:
                        lines = f.readlines()
                        if len(lines) > 1 and len(lines) > last_csv_line_read:
                            # Read the newest result row
                            row = lines[-1].strip().split(",")
                            if len(row) >= 14:
                                mbps, w, rt, xt, bs, tx, tx_mbps, csv_val, flow_thru, lat, inf, atk, preds, pred_thru = row[:14]
                                run_str = f"{len(lines)-1}"
                                self.call_from_thread(table.add_row, run_str, mbps, w, rt, xt, bs, csv_val, flow_thru, lat, pred_thru)
                            last_csv_line_read = len(lines)
                            
        process.wait()
        self.call_from_thread(log.write_line, "✅ Ablation study complete!")

if __name__ == "__main__":
    app = AblationTUI()
    app.run()
