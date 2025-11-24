import sys
import os
import json
import threading
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTextEdit, QPushButton, QLabel, QFileDialog, QMessageBox,
    QLineEdit, QDialog, QDialogButtonBox, QComboBox, QFormLayout,
    QInputDialog
)
from PySide6.QtCore import Qt, QTimer
from worker import Worker

class RetryDialog(QDialog):
    """
    Dialog to prompt the user to Retry or Skip.
    """
    def __init__(self, message, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Process Error")
        self.setModal(True)
        self.result_choice = "skip" # Default

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(message))

        button_box = QDialogButtonBox()
        retry_btn = button_box.addButton("Retry", QDialogButtonBox.AcceptRole)
        skip_btn = button_box.addButton("Skip", QDialogButtonBox.RejectRole)

        button_box.accepted.connect(self.on_retry)
        button_box.rejected.connect(self.on_skip)

        layout.addWidget(button_box)

    def on_retry(self):
        self.result_choice = "retry"
        self.accept()

    def on_skip(self):
        self.result_choice = "skip"
        self.accept()

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Markdown Converter Module")
        self.setGeometry(100, 100, 700, 700)

        # Config Data
        self.config_file = "configs.json"
        self.configs = {}
        self.load_all_configs()

        # Central Widget
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)

        # --- Section 1: Repo/Source Selection ---
        repo_layout = QHBoxLayout()
        repo_layout.addWidget(QLabel("Repo/Source Folder:"))
        self.repo_path_edit = QLineEdit()
        self.repo_path_edit.setPlaceholderText("e.g. C:\\marrow")
        self.repo_path_edit.textChanged.connect(self.scan_repo_for_modules)
        repo_layout.addWidget(self.repo_path_edit)

        browse_btn = QPushButton("Browse...")
        browse_btn.clicked.connect(self.browse_repo)
        repo_layout.addWidget(browse_btn)
        main_layout.addLayout(repo_layout)

        # --- Section 2: Module Info ---
        self.available_modules_label = QLabel("Available: None")
        self.available_modules_label.setWordWrap(True)
        self.available_modules_label.setStyleSheet("color: blue; font-weight: bold; margin: 10px 0;")
        main_layout.addWidget(self.available_modules_label)

        # --- Section 3: Module Selection ---
        mod_select_layout = QHBoxLayout()
        mod_select_layout.addWidget(QLabel("Select Modules to Convert:"))
        self.module_input_edit = QLineEdit()
        self.module_input_edit.setPlaceholderText("e.g. 5, 10-16")
        mod_select_layout.addWidget(self.module_input_edit)
        main_layout.addLayout(mod_select_layout)

        # --- Section 3.5: Output Folder ---
        output_layout = QHBoxLayout()
        output_layout.addWidget(QLabel("Output Folder:"))
        self.output_path_edit = QLineEdit()
        self.output_path_edit.setPlaceholderText("Select where to save MD files...")
        output_layout.addWidget(self.output_path_edit)

        browse_output_btn = QPushButton("Browse...")
        browse_output_btn.clicked.connect(self.browse_output)
        output_layout.addWidget(browse_output_btn)
        main_layout.addLayout(output_layout)

        # --- Section 4: Logs ---
        self.log_area = QTextEdit()
        self.log_area.setReadOnly(True)
        self.log_area.setStyleSheet("background-color: #2b2b2b; color: #ffffff; font-family: Consolas;")
        main_layout.addWidget(self.log_area)

        # --- Section 5: Config Management ---
        config_layout = QHBoxLayout()
        config_layout.addWidget(QLabel("Config:"))
        self.config_combo = QComboBox()
        self.config_combo.setPlaceholderText("Select a config...")
        self.config_combo.activated.connect(self.load_configuration)
        config_layout.addWidget(self.config_combo)

        self.save_config_btn = QPushButton("Save Config")
        self.save_config_btn.clicked.connect(self.save_configuration)
        config_layout.addWidget(self.save_config_btn)

        self.delete_config_btn = QPushButton("Delete Config")
        self.delete_config_btn.clicked.connect(self.delete_configuration)
        config_layout.addWidget(self.delete_config_btn)
        main_layout.addLayout(config_layout)

        self.populate_config_combo()

        # --- Section 6: Buttons ---
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.start_btn = QPushButton("Start Processing")
        self.start_btn.clicked.connect(self.start_processing)
        self.start_btn.setFixedHeight(40)
        self.start_btn.setStyleSheet("background-color: #4CAF50; color: white; font-weight: bold;")
        btn_layout.addWidget(self.start_btn)

        main_layout.addLayout(btn_layout)

        # Status Bar
        self.statusBar().showMessage("Ready")

        # Worker
        self.worker = None
        self.worker_thread = None

        # Initial Scan
        if self.repo_path_edit.text():
            self.scan_repo_for_modules()

    # --- Config Methods ---
    def load_all_configs(self):
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r') as f:
                    self.configs = json.load(f)
            except (json.JSONDecodeError, IOError):
                self.configs = {}

    def save_all_configs(self):
        try:
            with open(self.config_file, 'w') as f:
                json.dump(self.configs, f, indent=4)
        except IOError as e:
            QMessageBox.critical(self, "Error", f"Could not save configs to file: {e}")

    def populate_config_combo(self):
        self.config_combo.clear()
        self.config_combo.addItem("Select a config...")
        self.config_combo.addItems(sorted(self.configs.keys()))

    def save_configuration(self):
        config_name, ok = QInputDialog.getText(self, "Save Configuration", "Enter a name for this configuration:")
        if ok and config_name:
            self.configs[config_name] = {
                "repo_path": self.repo_path_edit.text(),
                "output_path": self.output_path_edit.text()
            }
            self.save_all_configs()
            self.populate_config_combo()
            self.config_combo.setCurrentText(config_name)
            QMessageBox.information(self, "Success", f"Configuration '{config_name}' saved.")

    def load_configuration(self):
        config_name = self.config_combo.currentText()
        if config_name and config_name != "Select a config...":
            config_data = self.configs.get(config_name)
            if config_data:
                self.repo_path_edit.setText(config_data.get("repo_path", ""))
                self.output_path_edit.setText(config_data.get("output_path", ""))

    def delete_configuration(self):
        config_name = self.config_combo.currentText()
        if config_name and config_name != "Select a config...":
            reply = QMessageBox.question(self, "Delete Configuration",
                                       f"Are you sure you want to delete '{config_name}'?",
                                       QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if reply == QMessageBox.Yes:
                if config_name in self.configs:
                    del self.configs[config_name]
                    self.save_all_configs()
                    self.populate_config_combo()
                    QMessageBox.information(self, "Success", f"Configuration '{config_name}' deleted.")

    # --- UI Logic ---
    def browse_output(self):
        directory = QFileDialog.getExistingDirectory(self, "Select Output Directory", self.output_path_edit.text())
        if directory:
            self.output_path_edit.setText(directory)

    def browse_repo(self):
        directory = QFileDialog.getExistingDirectory(self, "Select Repo/Source Directory", self.repo_path_edit.text())
        if directory:
            self.repo_path_edit.setText(directory)

    def scan_repo_for_modules(self):
        path = self.repo_path_edit.text()
        if not path or not os.path.isdir(path):
            self.available_modules_label.setText("Available: Invalid Path")
            return

        # Use a temporary worker just to scan logic?
        # Or just import logic. Since scanning is fast, I'll instantiate a dummy worker to use its method
        # or just reimplement logic. But reusing is better.
        try:
            # We can use the Worker class statically or instantiate lightly
            temp_worker = Worker(path, [])
            _, display_str = temp_worker.scan_modules()
            self.available_modules_label.setText(display_str)
        except Exception as e:
             self.available_modules_label.setText(f"Error scanning: {e}")


    def start_processing(self):
        repo_path = self.repo_path_edit.text()
        output_path = self.output_path_edit.text()
        module_input = self.module_input_edit.text()

        if not repo_path or not os.path.isdir(repo_path):
            QMessageBox.warning(self, "Input Error", "Please select a valid repo path.")
            return

        if not output_path or not os.path.isdir(output_path):
            QMessageBox.warning(self, "Input Error", "Please select a valid output path.")
            return

        if not module_input:
            QMessageBox.warning(self, "Input Error", "Please enter module numbers.")
            return

        # Parse modules
        module_numbers = []
        try:
            parts = [part.strip() for part in module_input.split(',')]
            for part in parts:
                if '-' in part:
                    start, end = map(int, part.split('-'))
                    module_numbers.extend(range(start, end + 1))
                else:
                    module_numbers.append(int(part))
            module_numbers = sorted(list(set(module_numbers)))
        except ValueError:
             QMessageBox.warning(self, "Input Error", "Invalid module format. Use numbers and ranges (e.g., 1, 5-10).")
             return

        if not module_numbers:
             QMessageBox.warning(self, "Input Error", "No valid modules selected.")
             return

        # UI State
        self.start_btn.setEnabled(False)
        self.repo_path_edit.setEnabled(False)
        self.output_path_edit.setEnabled(False)
        self.module_input_edit.setEnabled(False)
        self.log_area.clear()

        # Setup Worker
        self.worker = Worker(repo_path, output_path, module_numbers)
        self.worker_thread = threading.Thread(target=self.worker.run, daemon=True)

        self.worker.signals.progress.connect(self.append_log)
        self.worker.signals.status.connect(self.update_status)
        self.worker.signals.finished.connect(self.on_process_finished)
        self.worker.signals.request_retry.connect(self.show_retry_dialog)

        self.worker_thread.start()

    def append_log(self, message):
        self.log_area.append(message)
        # Scroll to bottom
        scrollbar = self.log_area.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def update_status(self, message):
        self.statusBar().showMessage(message)

    def show_retry_dialog(self, message, retry_event):
        """
        Shows the retry dialog. This slot is called from the worker thread context
        via signal, but in PySide signals are thread-safe and this runs on main thread loop?
        Actually, if we use standard python threading, we need to be careful.
        However, PySide signals connected to GUI slots usually execute in the GUI thread.
        """
        dialog = RetryDialog(message, self)
        if dialog.exec() == QDialog.Accepted:
            # Check which specific choice
            if dialog.result_choice == "retry":
                self.worker.retry_decision = "retry"
            else: # Should not happen if Accept is mapped to Retry, but just in case
                self.worker.retry_decision = "retry"
        else:
            # Reject usually means Cancel or Skip
            self.worker.retry_decision = "skip"

        retry_event.set()

    def on_process_finished(self):
        self.start_btn.setEnabled(True)
        self.repo_path_edit.setEnabled(True)
        self.output_path_edit.setEnabled(True)
        self.module_input_edit.setEnabled(True)
        self.statusBar().showMessage("Processing Completed.")
        QMessageBox.information(self, "Done", "Processing finished!")

    def closeEvent(self, event):
        if self.worker:
            self.worker.stop()
        event.accept()

def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
