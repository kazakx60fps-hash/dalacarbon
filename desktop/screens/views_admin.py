"""Admin мәзірі — пайдаланушылар мен алқаптарға арналған кестелер."""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QHeaderView, QHBoxLayout, QLineEdit, QTableWidget,
    QTableWidgetItem, QTabWidget,
)

from ..api import ApiError, run_async
from ..formatting import number
from ..theme import DASH
from ..widgets.base import Button, GlassCard, label
from .views_main import View


class AdminTable(GlassCard):
    def __init__(self, ctx, columns: list[tuple[str, str]], fetch: Callable, data_key: str, placeholder: str):
        super().__init__(padding=18, spacing=12)
        self.ctx, self.columns, self.fetch, self.data_key = ctx, columns, fetch, data_key
        self.records: list[dict] = []
        self.filtered: list[dict] = []
        self.loading = False

        toolbar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(placeholder)
        self.search.setAccessibleName(placeholder)
        self.search.textChanged.connect(self.render_rows)
        toolbar.addWidget(self.search, 1)
        self.refresh_button = Button("Жаңарту", "outline-ink", "refresh", self.reload)
        toolbar.addWidget(self.refresh_button)
        self.body().addLayout(toolbar)

        self.status = label("", "muted", wrap=True)
        self.body().addWidget(self.status)
        self.table = QTableWidget(0, len(columns))
        self.table.setHorizontalHeaderLabels([title for _, title in columns])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setWordWrap(False)
        self.table.setMinimumHeight(250)
        self.table.setStyleSheet(
            f"QTableWidget {{ color: {DASH.ink}; background: {DASH.cream}; border: 0;"
            f" gridline-color: rgba(42,26,20,30); selection-background-color: #e1c3a7; selection-color: {DASH.ink}; }}"
            f" QHeaderView::section {{ color: {DASH.ink}; background: #f1dfcc; padding: 8px; border: 0;"
            " font-weight: 650; }"
        )
        self.body().addWidget(self.table, 1)

    def reload(self) -> None:
        if self.loading:
            return
        self.loading = True
        self.refresh_button.setEnabled(False)
        self.records = []
        self.render_rows()
        run_async(self.fetch, self._loaded, self._failed)

    def _loaded(self, data: dict) -> None:
        self.loading = False
        self.refresh_button.setEnabled(True)
        self.records = data[self.data_key]
        self.render_rows()

    def _failed(self, error: ApiError) -> None:
        self.loading = False
        self.refresh_button.setEnabled(True)
        self.status.setText(error.message)
        self.ctx.handle_api_error(error)

    def text_for(self, row: dict, key: str) -> str:
        if key == "role":
            return row["role"].capitalize()
        if key == "full_name":
            return row["full_name"] or row["username"]
        if key == "area_ha":
            return number(row["area_ha"])
        return str(row[key])

    def render_rows(self) -> None:
        query = self.search.text().strip().casefold()
        self.filtered = [
            row for row in self.records if any(query in self.text_for(row, key).casefold() for key, _ in self.columns)
        ]
        self.table.clearSelection()
        self.table.setRowCount(len(self.filtered))
        for row_index, row in enumerate(self.filtered):
            for col_index, (key, _) in enumerate(self.columns):
                text = self.text_for(row, key)
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                self.table.setItem(row_index, col_index, item)
        if self.loading:
            self.status.setText("Жүктелуде…")
        elif self.filtered:
            self.status.setText(f"Көрсетілген жазба саны: {len(self.filtered)}")
        else:
            self.status.setText("Жазба табылмады.")


class UsersTable(AdminTable):
    def __init__(self, ctx):
        super().__init__(ctx, [("full_name", "Аты"), ("username", "Логин"), ("email", "Email"), ("role", "Рөл")],
                         ctx.api.admin_users, "users", "Пайдаланушыны іздеу")
        self.saving = False
        self.role = QComboBox()
        self.role.setAccessibleName("Жаңа рөл")
        self.role.addItem("User", "user")
        self.role.addItem("Admin", "admin")
        self.save_button = Button("Рөлді сақтау", "ink", "check", self.save_role)
        footer = QHBoxLayout()
        self.selection_label = label("Рөлін өзгерту үшін пайдаланушыны таңдаңыз.", "muted", wrap=True)
        footer.addWidget(self.selection_label, 1)
        footer.addWidget(self.role)
        footer.addWidget(self.save_button)
        self.body().addLayout(footer)
        self.table.itemSelectionChanged.connect(self.select_user)
        self.role.currentIndexChanged.connect(self.update_controls)
        self.select_user()

    def selected_user(self) -> dict | None:
        selected = self.table.selectedItems()
        return self.filtered[selected[0].row()] if selected else None

    def select_user(self) -> None:
        user = self.selected_user()
        self.selection_label.setText(user["username"] if user else "Рөлін өзгерту үшін пайдаланушыны таңдаңыз.")
        if user:
            self.role.setCurrentIndex(self.role.findData(user["role"]))
        self.update_controls()

    def update_controls(self) -> None:
        user = self.selected_user()
        enabled = bool(user and user["id"] != self.ctx.user["id"] and not self.saving)
        self.role.setEnabled(enabled)
        self.save_button.setEnabled(enabled and self.role.currentData() != user["role"])

    def save_role(self) -> None:
        user = self.selected_user()
        if user is None or not self.save_button.isEnabled():
            return
        role = self.role.currentData()
        self.saving = True
        self.update_controls()
        run_async(lambda: self.ctx.api.admin_change_role(user["id"], role), self._saved, self._save_failed)

    def _saved(self, data: dict) -> None:
        self.saving = False
        self.ctx.toast(f"{data['user']['username']} рөлі жаңартылды.")
        self.reload()

    def _save_failed(self, error: ApiError) -> None:
        self.saving = False
        self.update_controls()
        self.ctx.handle_api_error(error)


class AdminView(View):
    title = "Әкімшілік"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.header(self.title, "Пайдаланушылардың рөлдері және шаруашылықтардың алқаптары")
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(
            "QTabWidget::pane { border: 0; background: transparent; }"
            " QTabBar { background: transparent; }"
            f" QTabBar::tab {{ color: {DASH.ink}; background: transparent; padding: 9px 16px;"
            " border-radius: 10px; margin: 0 4px 6px 0; }"
            f" QTabBar::tab:selected {{ background: {DASH.cream}; font-weight: 650; }}"
            " QTabBar::tab:!selected { background: rgba(255,246,239,80); }"
            " QTabBar::tab:!selected:hover { background: rgba(255,246,239,105); }"
        )
        self.tabs.addTab(UsersTable(ctx), "Пайдаланушылар")
        self.tabs.addTab(AdminTable(ctx, [("name", "Алқап"), ("owner_name", "Иесі"), ("owner_username", "Логин"),
                                          ("area_ha", "Ауданы, га"), ("crop", "Дақыл")],
                                    ctx.api.admin_parcels, "parcels", "Алқапты немесе иесін іздеу"), "Барлық алқаптар")
        self.lay.addWidget(self.tabs, 1)
        self.tabs.currentChanged.connect(self.load_tab)

    def load_tab(self) -> None:
        if self.ctx.is_admin:
            self.tabs.currentWidget().reload()

    def on_enter(self) -> None:
        super().on_enter()
        self.load_tab()
