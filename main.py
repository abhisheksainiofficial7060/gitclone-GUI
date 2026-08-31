import sys
import os
import csv
import subprocess
import threading
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem,
    QHeaderView, QFileDialog, QMessageBox, QTextEdit, QTabWidget,
    QGroupBox, QProgressBar, QSplitter, QFrame, QAbstractItemView
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QSize
from PyQt5.QtGui import QFont, QColor, QPalette, QIcon


# ── Worker thread for cloning ──────────────────────────────────────────────────
class CloneWorker(QThread):
    log_signal   = pyqtSignal(str)
    done_signal  = pyqtSignal(int, int)   # success, failed

    def __init__(self, repos, dest):
        super().__init__()
        self.repos = repos
        self.dest  = dest

    def run(self):
        success = failed = 0
        for r in self.repos:
            service = r["service"]
            repo    = r["repo"]
            link    = r["link"]
            path    = os.path.join(self.dest, service)
            os.makedirs(path, exist_ok=True)
            target  = os.path.join(path, repo)

            self.log_signal.emit(f"▶  Cloning  {service}/{repo} ...")
            try:
                result = subprocess.run(
                    ["git", "clone", link, target],
                    capture_output=True, text=True
                )
                if result.returncode == 0:
                    self.log_signal.emit(f"✔  Done     {service}/{repo}\n")
                    success += 1
                else:
                    err = result.stderr.strip().splitlines()[-1] if result.stderr.strip() else "unknown error"
                    self.log_signal.emit(f"✖  Failed   {service}/{repo}  →  {err}\n")
                    failed += 1
            except FileNotFoundError:
                self.log_signal.emit("✖  git not found. Make sure Git is installed and in PATH.\n")
                failed += 1
                break
        self.done_signal.emit(success, failed)


# ── Main Window ────────────────────────────────────────────────────────────────
class GitRepoManager(QMainWindow):
    def __init__(self):
        super().__init__()
        self.repos  = []
        self.worker = None
        self._build_ui()

    # ── UI construction ────────────────────────────────────────────────────────
    def _build_ui(self):
        self.setWindowTitle("Git Repo Manager")
        self.setMinimumSize(900, 640)
        self.resize(1000, 700)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        # Title
        title = QLabel("Git Repo Manager")
        title.setFont(QFont("Segoe UI", 16, QFont.Bold))
        root.addWidget(title)

        sub = QLabel("Add repos, set a destination folder, then clone everything at once.")
        sub.setStyleSheet("color: #666;")
        root.addWidget(sub)

        # ── Destination row ────────────────────────────────────────────────────
        dest_box = QGroupBox("Clone destination")
        dest_lay = QHBoxLayout(dest_box)
        self.dest_edit = QLineEdit()
        self.dest_edit.setPlaceholderText("C:\\Users\\YourName\\projects")
        browse_btn = QPushButton("Browse…")
        browse_btn.setFixedWidth(90)
        browse_btn.clicked.connect(self._browse_dest)
        dest_lay.addWidget(self.dest_edit)
        dest_lay.addWidget(browse_btn)
        root.addWidget(dest_box)

        # ── Add repo form ──────────────────────────────────────────────────────
        form_box = QGroupBox("Add repository")
        form_lay = QHBoxLayout(form_box)
        self.svc_edit  = QLineEdit(); self.svc_edit.setPlaceholderText("Service name  e.g. auth-service")
        self.repo_edit = QLineEdit(); self.repo_edit.setPlaceholderText("Repo name  e.g. auth-repo")
        self.link_edit = QLineEdit(); self.link_edit.setPlaceholderText("Repo link  e.g. https://github.com/org/repo.git")
        add_btn = QPushButton("+ Add")
        add_btn.setFixedWidth(70)
        add_btn.setStyleSheet("background:#0078D4; color:white; border:none; border-radius:4px; padding:5px;")
        add_btn.clicked.connect(self._add_repo)
        self.link_edit.returnPressed.connect(self._add_repo)
        form_lay.addWidget(QLabel("Service:"))
        form_lay.addWidget(self.svc_edit, 2)
        form_lay.addWidget(QLabel("Repo:"))
        form_lay.addWidget(self.repo_edit, 2)
        form_lay.addWidget(QLabel("Link:"))
        form_lay.addWidget(self.link_edit, 4)
        form_lay.addWidget(add_btn)
        root.addWidget(form_box)

        # ── Splitter: table + log ──────────────────────────────────────────────
        splitter = QSplitter(Qt.Vertical)

        # Table
        table_frame = QFrame()
        tbl_lay = QVBoxLayout(table_frame)
        tbl_lay.setContentsMargins(0, 0, 0, 0)

        tbl_header = QHBoxLayout()
        self.count_label = QLabel("0 repos")
        self.count_label.setStyleSheet("color:#666; font-size:12px;")
        import_btn  = QPushButton("Import CSV")
        export_btn  = QPushButton("Export CSV")
        del_btn     = QPushButton("Delete selected")
        del_btn.setStyleSheet("color:#c00;")
        import_btn.clicked.connect(self._import_csv)
        export_btn.clicked.connect(self._export_csv)
        del_btn.clicked.connect(self._delete_selected)
        for w in [self.count_label, import_btn, export_btn, del_btn]:
            tbl_header.addWidget(w)
        tbl_header.addStretch()
        tbl_lay.addLayout(tbl_header)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Service name", "Repo name", "Repo link"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        tbl_lay.addWidget(self.table)
        splitter.addWidget(table_frame)

        # Log area
        log_frame = QFrame()
        log_lay = QVBoxLayout(log_frame)
        log_lay.setContentsMargins(0, 0, 0, 0)
        log_label = QLabel("Clone log")
        log_label.setStyleSheet("font-weight:600; font-size:12px;")
        log_lay.addWidget(log_label)
        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setFont(QFont("Consolas", 10))
        self.log_box.setStyleSheet("background:#1e1e1e; color:#d4d4d4; border-radius:4px;")
        log_lay.addWidget(self.log_box)
        splitter.addWidget(log_frame)
        splitter.setSizes([380, 180])
        root.addWidget(splitter, 1)

        # ── Bottom bar ─────────────────────────────────────────────────────────
        bottom = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.progress.setFixedHeight(6)
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("color:#666; font-size:12px;")
        self.clone_btn = QPushButton("Clone all repos")
        self.clone_btn.setFixedHeight(36)
        self.clone_btn.setStyleSheet(
            "background:#107C10; color:white; font-weight:600; border:none;"
            "border-radius:4px; padding:0 20px; font-size:13px;"
        )
        self.clone_btn.clicked.connect(self._start_clone)
        bottom.addWidget(self.status_label)
        bottom.addStretch()
        bottom.addWidget(self.progress)
        bottom.addWidget(self.clone_btn)
        root.addLayout(bottom)

        self._apply_style()

    def _apply_style(self):
        self.setStyleSheet("""
            QMainWindow, QWidget { background: #f5f5f5; font-family: 'Segoe UI'; font-size: 13px; }
            QGroupBox { border: 1px solid #ddd; border-radius: 6px; margin-top: 8px; padding: 8px; background: white; }
            QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: #444; font-size: 12px; }
            QLineEdit { border: 1px solid #ccc; border-radius: 4px; padding: 5px 8px; background: white; }
            QLineEdit:focus { border-color: #0078D4; }
            QPushButton { border: 1px solid #ccc; border-radius: 4px; padding: 5px 12px; background: white; }
            QPushButton:hover { background: #e8e8e8; }
            QTableWidget { border: 1px solid #ddd; border-radius: 4px; background: white; gridline-color: #eee; }
            QHeaderView::section { background: #f0f0f0; border: none; border-bottom: 1px solid #ddd; padding: 6px; font-weight: 600; }
            QProgressBar { border: none; background: #ddd; border-radius: 3px; }
            QProgressBar::chunk { background: #107C10; border-radius: 3px; }
        """)

    # ── Actions ────────────────────────────────────────────────────────────────
    def _browse_dest(self):
        path = QFileDialog.getExistingDirectory(self, "Select destination folder")
        if path:
            self.dest_edit.setText(path)

    def _add_repo(self):
        svc  = self.svc_edit.text().strip()
        repo = self.repo_edit.text().strip()
        link = self.link_edit.text().strip()
        if not svc or not repo or not link:
            QMessageBox.warning(self, "Missing fields", "Please fill in all three fields.")
            return
        self.repos.append({"service": svc, "repo": repo, "link": link})
        self._refresh_table()
        self.svc_edit.clear(); self.repo_edit.clear(); self.link_edit.clear()
        self.svc_edit.setFocus()

    def _refresh_table(self):
        self.table.setRowCount(0)
        for r in self.repos:
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setItem(row, 0, QTableWidgetItem(r["service"]))
            self.table.setItem(row, 1, QTableWidgetItem(r["repo"]))
            self.table.setItem(row, 2, QTableWidgetItem(r["link"]))
        self.count_label.setText(f"{len(self.repos)} repo{'s' if len(self.repos)!=1 else ''}")

    def _delete_selected(self):
        rows = sorted(set(i.row() for i in self.table.selectedItems()), reverse=True)
        for r in rows:
            self.repos.pop(r)
        self._refresh_table()

    def _import_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import CSV", "", "CSV files (*.csv)")
        if not path:
            return
        try:
            with open(path, newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                added = 0
                for row in reader:
                    svc  = row.get("service_name", "").strip()
                    repo = row.get("repo_name", "").strip()
                    link = row.get("repo_link", "").strip()
                    if svc and repo and link:
                        self.repos.append({"service": svc, "repo": repo, "link": link})
                        added += 1
            self._refresh_table()
            QMessageBox.information(self, "Imported", f"Imported {added} repos from CSV.")
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))

    def _export_csv(self):
        if not self.repos:
            QMessageBox.warning(self, "No repos", "Add some repos first."); return
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", "repos.csv", "CSV files (*.csv)")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["service_name", "repo_name", "repo_link"])
            writer.writeheader()
            for r in self.repos:
                writer.writerow({"service_name": r["service"], "repo_name": r["repo"], "repo_link": r["link"]})
        QMessageBox.information(self, "Exported", f"Saved to {path}")

    def _start_clone(self):
        if not self.repos:
            QMessageBox.warning(self, "No repos", "Add at least one repo."); return
        dest = self.dest_edit.text().strip()
        if not dest:
            QMessageBox.warning(self, "No destination", "Set a destination folder first."); return

        self.log_box.clear()
        self.clone_btn.setEnabled(False)
        self.clone_btn.setText("Cloning…")
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)  # indeterminate

        self.worker = CloneWorker(self.repos, dest)
        self.worker.log_signal.connect(self._append_log)
        self.worker.done_signal.connect(self._clone_done)
        self.worker.start()

    def _append_log(self, msg):
        self.log_box.append(msg)

    def _clone_done(self, success, failed):
        self.progress.setVisible(False)
        self.clone_btn.setEnabled(True)
        self.clone_btn.setText("Clone all repos")
        total = success + failed
        self.status_label.setText(f"Done — {success}/{total} cloned successfully")
        self._append_log(f"\n── Finished: {success} succeeded, {failed} failed ──")
        if failed == 0:
            QMessageBox.information(self, "Done", f"All {success} repos cloned successfully!")
        else:
            QMessageBox.warning(self, "Done with errors", f"{success} succeeded, {failed} failed.\nCheck the log for details.")


# ── Entry point ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    win = GitRepoManager()
    win.show()
    sys.exit(app.exec_())