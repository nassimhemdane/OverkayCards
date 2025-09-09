from PySide6.QtCore import (
    Qt,
    QAbstractNativeEventFilter,
    QCoreApplication,
    QRectF,
    QMimeData,
    QPointF,
    Signal,
    QTimer,
)
from PySide6.QtGui import (
    QKeySequence,
    QShortcut,
    QPixmap,
    QPainter,
    QColor,
    QFont,
    QPen,
    QDrag,
    QIcon,
    QTransform,
)
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSizeGrip,
    QApplication,
    QMenu,
    QSpinBox,
    QFrame,
)

from PySide6.QtCore import QSize, QTimer

import sys
import os
from pathlib import Path
from .cards import Deck, Hand, DEFAULT_CARDS


IS_WINDOWS = sys.platform.startswith("win")

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32

    GWL_EXSTYLE = -20
    WS_EX_LAYERED = 0x00080000
    WS_EX_TRANSPARENT = 0x00000020
    WM_HOTKEY = 0x0312
    MOD_NOREPEAT = 0x4000
    VK_F8 = 0x77

    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    class MSG(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("message", wintypes.UINT),
            ("wParam", wintypes.WPARAM),
            ("lParam", wintypes.LPARAM),
            ("time", wintypes.DWORD),
            ("pt", POINT),
        ]

    class WinHotkeyFilter(QAbstractNativeEventFilter):
        def __init__(self, on_f8):
            super().__init__()
            self.on_f8 = on_f8

        def nativeEventFilter(self, eventType, message):
            if eventType != "windows_generic_MSG":
                return False, 0
            try:
                msg = MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and msg.wParam == 1:
                    self.on_f8()
                    return True, 0
            except Exception:
                pass
            return False, 0


class OverlayWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()

        # Transparent, frameless, always on top
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        # Root layout
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)

        # Transparent panel (no background chrome)
        self.panel = QWidget(self)
        self.panel.setObjectName("panel")
        root.addWidget(self.panel)

        # Main horizontal split: left tokens rail + right content
        main_h = QHBoxLayout(self.panel)
        main_h.setContentsMargins(0, 0, 0, 0)
        main_h.setSpacing(8)

        # Left column with tokens rail anchored at bottom
        left_col = QWidget(self.panel)
        left_col_layout = QVBoxLayout(left_col)
        left_col_layout.setContentsMargins(0, 0, 0, 0)
        left_col_layout.setSpacing(0)
        left_col_layout.addStretch(1)
        self.tokens_rail = TokensRail(left_col)
        left_col_layout.addWidget(self.tokens_rail, 0, alignment=Qt.AlignLeft | Qt.AlignBottom)
        main_h.addWidget(left_col, 0)

        # Right content column
        content_col = QWidget(self.panel)
        panel_layout = QVBoxLayout(content_col)
        panel_layout.setContentsMargins(4, 4, 4, 4)
        panel_layout.setSpacing(8)
        main_h.addWidget(content_col, 1)

        # Controls row
        controls = QHBoxLayout()
        panel_layout.addLayout(controls)

        self.status = QLabel("Overlay ready - click-through: OFF", self)
        controls.addWidget(self.status, 1)

        self.toggle_btn = QPushButton("Toggle Click-Through (F8)", self)
        self.toggle_btn.clicked.connect(self.toggle_click_through)
        controls.addWidget(self.toggle_btn)

        self.quit_btn = QPushButton("Quit", self)
        self.quit_btn.clicked.connect(self.safe_quit)
        controls.addWidget(self.quit_btn)

        # Players indicator (server connections)
        self.players_label = QLabel("Players: --", self)
        controls.addWidget(self.players_label)

        self.opacity_label = QLabel("Opacity", self)
        controls.addWidget(self.opacity_label)
        self.opacity = QSlider(Qt.Horizontal, self)
        self.opacity.setMinimum(20)
        self.opacity.setMaximum(100)
        self.opacity.setValue(95)
        self.opacity.valueChanged.connect(self.apply_opacity)
        controls.addWidget(self.opacity)

        self.scale_label = QLabel("Scale", self)
        controls.addWidget(self.scale_label)
        self.scale = QSlider(Qt.Horizontal, self)
        self.scale.setMinimum(50)
        self.scale.setMaximum(200)
        self.scale.setValue(100)
        self.scale.valueChanged.connect(self.on_scale_changed)
        controls.addWidget(self.scale)

        # Action row
        # Removed inline Draw button (deck button provides draw)
        # Admin toggle button
        self.admin_btn = QPushButton("Admin", self)
        self.admin_btn.clicked.connect(self.toggle_admin_mode)
        controls.addWidget(self.admin_btn)

        # Split drop overlay (left=throw, right=play). Only visible during drag
        self.split_overlay = SplitDropOverlay(self)
        self.split_overlay.setGeometry(self.rect())
        self.split_overlay.hide()
        self.split_overlay.dropTrash.connect(self._on_trash_drop)
        self.split_overlay.dropPlay.connect(self._on_play_drop)

        # Hand fan view (bottom)
        self.hand_view = HandFanView(self.panel, self.render_card_pixmap)
        panel_layout.addWidget(self.hand_view, 1)

        # Resize grip bottom-right
        grip_row = QHBoxLayout()
        grip_row.addStretch(1)
        self._grip = QSizeGrip(self.panel)
        grip_row.addWidget(self._grip, 0, alignment=Qt.AlignRight | Qt.AlignBottom)
        panel_layout.addLayout(grip_row)

        # Styling: transparent panel; keep control styles
        self.setStyleSheet(
            """
            QWidget#panel { background: rgba(0,0,0,0); border: none; }
            QLabel { color: #f0f0f0; }
            QPushButton { color: #f0f0f0; background: rgba(20,20,20,0.35); border: 1px solid rgba(255,255,255,0.18); padding: 6px 10px; border-radius: 6px; }
            QPushButton:hover { background: rgba(20,20,20,0.5); }
            QSlider::groove:horizontal { height: 4px; background: rgba(255,255,255,0.2); }
            QSlider::handle:horizontal { background: #6ee7ff; width: 12px; margin: -6px 0; border-radius: 6px; }
            QPushButton#tokenStrength { background: rgba(190,50,50,0.55); border: 1px solid rgba(255,120,120,0.6); }
            QPushButton#tokenStrength:hover { background: rgba(190,50,50,0.7); }
            QPushButton#tokenAgility { background: rgba(60,120,210,0.55); border: 1px solid rgba(120,180,255,0.6); }
            QPushButton#tokenAgility:hover { background: rgba(60,120,210,0.7); }
            QPushButton#tokenSpirit { background: rgba(120,60,180,0.55); border: 1px solid rgba(200,140,255,0.6); }
            QPushButton#tokenSpirit:hover { background: rgba(120,60,180,0.7); }
            QPushButton#tokenSocial { background: rgba(30,160,120,0.55); border: 1px solid rgba(120,220,180,0.6); }
            QPushButton#tokenSocial:hover { background: rgba(30,160,120,0.7); }
            """
        )

        # State
        self._click_through = False
        self.apply_opacity()

        # Deck/Hand
        # Spirit markers and crystals must exist before first refresh
        self._spirit_count = 0  # leftmost NORMAL cards marked
        self._crystals: list[str] = []
        # Token pools defaults before first refresh
        self._token_spirit = 0
        self.deck = Deck(DEFAULT_CARDS)
        self.hand = Hand(self.deck, init_size=3)
        self._selected_index: int | None = None
        self.refresh_hand_ui()

        # Shortcuts
        self._shortcut = QShortcut(QKeySequence("F8"), self)
        self._shortcut.activated.connect(self.toggle_click_through)
        self._draw_shortcut = QShortcut(QKeySequence("D"), self)
        self._draw_shortcut.activated.connect(self.on_draw)
        # Removed Delete shortcut (no 'Throw Selected' button anymore)

        # Global hotkey (Windows)
        if IS_WINDOWS:
            self._install_global_hotkey()

        # Connect hand view signals
        self.hand_view.cardClicked.connect(self.on_hand_clicked_from_view)
        self.hand_view.cardDragRequested.connect(self.on_card_drag_from_view)
        self.hand_view.dragActiveChanged.connect(self._on_hand_drag_active)
        self.hand_view.reorderRequested.connect(self.on_reorder_requested)
        self.hand_view.externalRequested.connect(self.on_external_requested)

        # Start lightweight WebSocket listener to show players count
        try:
            self._start_players_listener()
        except Exception:
            # Optional: ignore failures; label stays "--"
            pass
        # Big deck button anchored on the left
        self.deck_button = DeckButton(self)
        self.deck_button.clicked.connect(self.on_draw)
        self.deck_button.raise_()

        # Tokens: initialize counts and connect actions
        self._token_strength = 3
        self.tokens_rail.set_strength(self._token_strength)
        self.tokens_rail.strengthClicked.connect(self.on_strength_token)
        # Agility token state and count
        self._token_agility = 3
        self.tokens_rail.set_agility(self._token_agility)
        self.tokens_rail.agilityRequested.connect(self.on_agility_request)
        self.tokens_rail.agilityChosen.connect(self.on_agility_chosen)
        # Spirit markers (icons on leftmost normal cards) + token pool
        self._token_spirit = 4
        self.tokens_rail.set_spirit(self._token_spirit)
        self.tokens_rail.spiritClicked.connect(self.on_spirit_token)
        # Social token (exact pick)
        self.tokens_rail.socialRequested.connect(self.on_social_request)
        self.tokens_rail.socialChosen.connect(self.on_social_chosen)
        self._token_social = 4
        self.tokens_rail.set_social(self._token_social)

        # Admin: panel on the right + backdrop text
        self._admin_mode = False
        self.admin_panel = AdminPanel(self)
        self.admin_panel.hide()
        self.admin_backdrop = AdminBackdrop(self)
        self.admin_backdrop.setGeometry(self.rect())
        self.admin_backdrop.hide()

    def _install_global_hotkey(self):
        try:
            hwnd = int(self.winId())
            user32.RegisterHotKey(hwnd, 1, MOD_NOREPEAT, VK_F8)
            self._hotkey_filter = WinHotkeyFilter(self.toggle_click_through)
            QCoreApplication.instance().installNativeEventFilter(self._hotkey_filter)
        except Exception:
            self._hotkey_filter = None

    def closeEvent(self, event):
        if IS_WINDOWS:
            try:
                hwnd = int(self.winId())
                user32.UnregisterHotKey(hwnd, 1)
            except Exception:
                pass
        super().closeEvent(event)

    def resizeEvent(self, event):
        # Anchor the deck button to the far left
        super().resizeEvent(event)
        if hasattr(self, "deck_button") and self.deck_button is not None:
            w = self.deck_button.width()
            h = self.deck_button.height()
            x = 12
            y = max(12, (self.height() - h) // 2)
            self.deck_button.move(x, y)
        # Backdrop follows window size
        if hasattr(self, "admin_backdrop") and self.admin_backdrop is not None:
            self.admin_backdrop.setGeometry(self.rect())
        # Center admin panel when visible
        if hasattr(self, "admin_panel") and self.admin_panel is not None and self.admin_panel.isVisible():
            self._position_admin_panel()

    def _position_admin_panel(self):
        # Compute centered size/position for admin panel
        if not hasattr(self, 'admin_panel') or self.admin_panel is None:
            return
        size = self.admin_panel.sizeHint()
        pw = min(max(320, size.width()), int(self.width() * 0.6))
        ph = min(max(280, size.height()), int(self.height() * 0.8))
        self.admin_panel.resize(pw, ph)
        cx = (self.width() - pw) // 2
        cy = (self.height() - ph) // 2
        self.admin_panel.move(max(0, cx), max(0, cy))

    def apply_opacity(self):
        self.setWindowOpacity(self.opacity.value() / 100.0)

    # --- Tokens ---
    def on_strength_token(self):
        if self._token_strength <= 0:
            # No charges left; ignore
            return
        # Use one charge and draw a card
        used = self.on_draw()
        # on_draw returns None; ensure card added regardless
        self._token_strength -= 1
        self.tokens_rail.set_strength(self._token_strength)
        # Brief status hint
        state = 'ON' if self._click_through else 'OFF'
        self.status.setText(f"Overlay ready - click-through: {state} | Strength used (+1)")

    def on_spirit_token(self):
        # Spend one token to mark next leftmost NORMAL card
        normals = len(self.hand.cards)
        if self._token_spirit <= 0 or self._spirit_count >= normals:
            self.status.setText("Cannot add Spirit: no tokens or no slots")
            return
        self._spirit_count += 1
        self._token_spirit -= 1
        self.refresh_hand_ui()

    def on_agility_request(self):
        # Require a selected card first
        if self._selected_index is None:
            self.status.setText("Select a card, then press Agility")
            return
        # Disallow agility on crystal cards (locked prefix)
        if self._selected_index < len(self._crystals):
            self.status.setText("Cannot use Agility on a crystalized card")
            return
        if self._token_agility <= 0:
            self.status.setText("No Agility uses left")
            return
        # Open the chooser near the button
        try:
            self.tokens_rail.open_agility_menu()
        except Exception:
            pass

    def on_agility_chosen(self, criterion: str):
        # Apply to the selected card and decrement
        if self._selected_index is None:
            return
        # Map UI index to normal index
        if self._selected_index < len(self._crystals):
            self.status.setText("Cannot use Agility on a crystalized card")
            return
        normal_idx = self._selected_index - len(self._crystals)
        changed = self._replace_card_with_criteria(normal_idx, criterion)
        if changed:
            self._token_agility = max(0, self._token_agility - 1)
            self.tokens_rail.set_agility(self._token_agility)
            label = {
                'red': 'Red', 'black': 'Black',
                'S': 'Spades', 'H': 'Hearts', 'D': 'Diamonds', 'C': 'Clubs'
            }.get(criterion, criterion)
            self.status.setText(f"Agility used: replaced with {label}")
        else:
            self.status.setText("Agility: no matching card available")

    # --- Social token ---
    def on_social_request(self):
        if self._selected_index is None:
            self.status.setText("Select a card, then press Social")
            return
        if self._selected_index < len(self._crystals):
            self.status.setText("Cannot use Social on a crystalized card")
            return
        try:
            self.tokens_rail.open_social_menu()
        except Exception:
            pass

    def on_social_chosen(self, code: str):
        if self._selected_index is None:
            return
        if self._selected_index < len(self._crystals):
            return
        normal_idx = self._selected_index - len(self._crystals)
        code = (code or "").upper()
        if 0 <= normal_idx < len(self.hand.cards):
            self.hand.cards[normal_idx] = code
            self.refresh_hand_ui()
            try:
                self.status.setText(f"Social used: {self._pretty_card_name(code)}")
            except Exception:
                self.status.setText("Social used")
            # Consume one social token
            if hasattr(self, '_token_social'):
                self._token_social = max(0, self._token_social - 1)
                self.tokens_rail.set_social(self._token_social)

    # --- Admin mode ---
    def toggle_admin_mode(self):
        self._admin_mode = not self._admin_mode
        if self._admin_mode:
            # Ensure click-through is off so UI is usable
            if self._click_through:
                self.toggle_click_through()
            self.admin_panel.sync_from_state()
            # Ensure backdrop covers entire window
            try:
                self.admin_backdrop.setGeometry(self.rect())
            except Exception:
                pass
            self.admin_backdrop.show()
            self.admin_backdrop.raise_()
            self.admin_panel.show()
            self._position_admin_panel()
            self.admin_panel.raise_()
            self.status.setText("Administration mode ON")
        else:
            self.admin_panel.hide()
            self.admin_backdrop.hide()
            self.status.setText("Administration mode OFF")

    def _admin_set_tokens(self, strength: int | None = None, agility: int | None = None,
                           spirit: int | None = None, social: int | None = None):
        if strength is not None:
            self._token_strength = max(0, int(strength))
            self.tokens_rail.set_strength(self._token_strength)
        if agility is not None:
            self._token_agility = max(0, int(agility))
            self.tokens_rail.set_agility(self._token_agility)
        if spirit is not None:
            self._token_spirit = max(0, int(spirit))
            self.tokens_rail.set_spirit(self._token_spirit)
        if social is not None:
            self._token_social = max(0, int(social))
            self.tokens_rail.set_social(self._token_social)
        self.refresh_hand_ui()

    def _admin_remove_selected(self):
        # Reuse existing throw selected logic
        self.on_throw_selected()

    def _admin_add_card(self, code: str, as_crystal: bool = False, where: str = 'selected'):
        code = (code or '').upper()
        if not code:
            return
        if as_crystal:
            self._crystals.insert(0, code)
            self.refresh_hand_ui()
            return
        # normal insert
        if where == 'selected' and self._selected_index is not None:
            idx = max(0, self._selected_index - len(self._crystals))
        elif where == 'left':
            idx = 0
        else:
            idx = len(self.hand.cards)
        idx = max(0, min(len(self.hand.cards), idx))
        self.hand.cards.insert(idx, code)
        self._selected_index = len(self._crystals) + idx
        self.refresh_hand_ui()

    def _replace_card_with_criteria(self, index: int, criterion: str) -> bool:
        # criterion: 'red'|'black' or one of 'S','H','D','C'
        if not (0 <= index < self.hand.size):
            return False
        import random
        crit = (criterion or '').upper()
        if crit in ("RED", "BLACK"):
            allowed = ("H", "D") if crit == "RED" else ("S", "C")
            candidates = [c for c in DEFAULT_CARDS if c[-1:].upper() in allowed]
        elif crit in ("S", "H", "D", "C"):
            candidates = [c for c in DEFAULT_CARDS if c.endswith(crit)]
        else:
            return False
        if not candidates:
            return False
        self.hand.cards[index] = random.choice(candidates)
        self.refresh_hand_ui()
        return True

    def _apply_os_click_through(self, enable: bool):
        if not IS_WINDOWS:
            return
        try:
            hwnd = int(self.winId())
            ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            if enable:
                ex |= (WS_EX_LAYERED | WS_EX_TRANSPARENT)
            else:
                ex &= ~WS_EX_TRANSPARENT
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex)
        except Exception:
            pass

    def toggle_click_through(self):
        self._click_through = not self._click_through
        self.setAttribute(Qt.WA_TransparentForMouseEvents, self._click_through)
        self._apply_os_click_through(self._click_through)
        state = "ON" if self._click_through else "OFF"
        self.status.setText(f"Overlay ready - click-through: {state}")
        # Hide all UI but cards when click-through is ON
        self._set_ui_visible(not self._click_through)

    def safe_quit(self):
        if self._click_through:
            self._click_through = False
            self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
            self._apply_os_click_through(False)
        QCoreApplication.quit()

    # --- Hand/UI ---
    def _set_ui_visible(self, visible: bool):
        # Controls
        for w in [
            self.status,
            self.toggle_btn,
            self.quit_btn,
            self.opacity_label,
            self.opacity,
            self.scale_label,
            self.scale,
            getattr(self, 'draw_btn', None),
            self._grip,
            self.deck_button,
            self.players_label,
        ]:
            if w is not None:
                w.setVisible(visible)
        # Layout stretches will remain; the hand_view stays visible
        # Split overlay is handled separately during drags

    def _on_hand_drag_active(self, active: bool):
        # Only show overlay when not in click-through mode
        if self._click_through:
            self.split_overlay.hide()
            return
        self.split_overlay.setGeometry(self.rect())
        if active:
            # Overlay must be on top to accept the drop; keep it very translucent
            self.split_overlay.raise_()
            self.split_overlay.show()
        else:
            self.split_overlay.hide()
    def refresh_hand_ui(self):
        normals = self.hand.to_list()
        display = list(self._crystals) + list(normals)
        self.hand_view.set_scale(self.scale.value())
        self.hand_view.set_cards(display)
        self.hand_view.set_selected(self._selected_index)
        # Clamp spirit count to number of NORMAL cards
        if self._spirit_count > len(normals):
            self._spirit_count = len(normals)
        # Update spirit visuals (offset by crystals count)
        self.hand_view.set_locked_prefix(len(self._crystals))
        self.hand_view.set_spirit_count(self._spirit_count)
        # Button enablement: need tokens and an available unmarked NORMAL card
        can_mark_more = self._spirit_count < len(normals)
        if hasattr(self, 'tokens_rail'):
            self.tokens_rail.set_spirit_enabled(self._token_spirit > 0 and can_mark_more)
            self.tokens_rail.set_spirit(self._token_spirit)
            # Keep Social label/state in sync
            if hasattr(self, '_token_social'):
                self.tokens_rail.set_social(self._token_social)
        self.status.setText(f"Cards: {len(display)} total ({len(normals)} normal, {len(self._crystals)} crystal)")

    def on_hand_clicked_from_view(self, idx: int):
        # Selection toggle
        if self._selected_index == idx:
            self._selected_index = None
        else:
            self._selected_index = idx
        self.refresh_hand_ui()

    def on_card_drag_from_view(self, index: int, label: str):
        # Drag handled by SplitDropOverlay
        pass

    def on_reorder_requested(self, src: int, dst: int):
        locked = len(self._crystals)
        total = locked + self.hand.size
        if not (0 <= src < total) or not (0 <= dst <= total):
            return
        if src < locked:
            return  # cannot move crystals
        if src == dst or src + 1 == dst:
            return  # no change
        n_src = src - locked
        n_dst = max(0, dst - locked)
        n = self.hand.size
        if not (0 <= n_src < n) or not (0 <= n_dst <= n):
            return
        card = self.hand.cards.pop(n_src)
        if n_dst > n_src:
            n_dst -= 1
        self.hand.cards.insert(n_dst, card)
        # keep selection on the moved card
        self._selected_index = locked + n_dst
        self.refresh_hand_ui()

    def on_external_requested(self, index: int, side: str):
        # Simulate play/throw based on side (index is in combined view space)
        locked = len(self._crystals)
        if index < locked:
            label = self._crystals[index]
        else:
            n_idx = index - locked
            if not (0 <= n_idx < self.hand.size):
                return
            label = self.hand.cards[n_idx]
        if side == 'left':
            self._on_trash_drop(index, label)
        else:
            self._on_play_drop(index, label)

    def on_draw(self):
        ok = self.hand.draw()
        if not ok:
            self.status.setText("Max 15 cards reached")
        else:
            if hasattr(self, 'deck_button') and self.deck_button is not None:
                try:
                    self.deck_button.trigger_burst("+1")
                    # Animate a flying card from deck to hand
                    label = self.hand.cards[-1]
                    pm = self.render_card_pixmap(label)
                    # start at deck center (in window coords)
                    dc = self.deck_button.mapTo(self, self.deck_button.rect().center())
                    start = QPointF(dc.x(), dc.y())
                    # end at the card's bottom-center anchor (same as fan layout)
                    n = len(self.hand.cards)
                    w, h = pm.width(), pm.height()
                    cx, cy, ang = self.hand_view._card_transform(n - 1, n, w, h)
                    anchor_pt = QPoint(int(cx), int(cy))
                    hp = self.hand_view.mapTo(self, anchor_pt)
                    end = QPointF(hp.x(), hp.y())
                    FlyingCard(self, pm, start, end, end_angle=ang, duration_ms=1100)
                except Exception:
                    pass
        self.refresh_hand_ui()
        return ok

    def on_throw_selected(self):
        if self._selected_index is None:
            self.status.setText("Select a card to throw")
            return
        idx = self._selected_index
        locked = len(self._crystals)
        if idx < locked:
            del self._crystals[idx]
            self.status.setText("Crystal thrown")
            self._selected_index = None
            self.refresh_hand_ui()
            return
        n_idx = idx - locked
        had_token = n_idx < self._spirit_count
        normals_before = len(self.hand.cards)
        label = self.hand.cards[n_idx] if 0 <= n_idx < len(self.hand.cards) else ""
        if self.hand.discard(n_idx):
            if had_token:
                unmarked_before = max(0, normals_before - self._spirit_count)
                if unmarked_before <= 0:
                    if label:
                        self._crystals.insert(0, label)
                        self._spirit_count = max(0, self._spirit_count - 1)
            self._selected_index = None
            self.status.setText("Card thrown")
        self.refresh_hand_ui()

    def _on_trash_drop(self, index: int, label: str):
        locked = len(self._crystals)
        if index < locked:
            # Throw a crystal card
            del self._crystals[index]
            self.status.setText("Crystal thrown")
            self._selected_index = None
            self.refresh_hand_ui()
            return
        # Normal card index
        n_idx = index - locked
        had_token = n_idx < self._spirit_count
        normals_before = len(self.hand.cards)
        if self.hand.discard(n_idx):
            self._selected_index = None
            # Spirit behavior on throw
            if had_token:
                unmarked_before = max(0, normals_before - self._spirit_count)
                if unmarked_before <= 0:
                    # No place to move token: crystallize the card and consume the token
                    self._crystals.insert(0, label)
                    self._spirit_count = max(0, self._spirit_count - 1)
                # else: token effectively moves; keep count unchanged
            self.status.setText("Card thrown")
            self.refresh_hand_ui()

    def _on_play_drop(self, index: int, label: str):
        locked = len(self._crystals)
        if index < locked:
            # Play a crystal card
            del self._crystals[index]
            self.status.setText("Crystal played")
            self._selected_index = None
            self.refresh_hand_ui()
            return
        n_idx = index - locked
        had_token = n_idx < self._spirit_count
        if self.hand.discard(n_idx):
            self._selected_index = None
            if had_token:
                # Always crystallize on play and consume the token
                self._crystals.insert(0, label)
                self._spirit_count = max(0, self._spirit_count - 1)
            self.status.setText("Card played")
            self.refresh_hand_ui()

    def on_scale_changed(self, value: int):
        self.hand_view.set_scale(value)
        if hasattr(self, "deck_button") and self.deck_button is not None:
            self.deck_button.set_scale(value)
            # reposition after size change
            self.resizeEvent(None)
        self.refresh_hand_ui()

    def resizeEvent(self, event):
        # Anchor the deck button to the far left and overlay to full window
        super().resizeEvent(event)
        try:
            if hasattr(self, "deck_button") and self.deck_button is not None:
                w = self.deck_button.width()
                h = self.deck_button.height()
                x = 12
                y = max(12, (self.height() - h) // 2)
                self.deck_button.move(x, y)
        finally:
            if hasattr(self, "split_overlay") and self.split_overlay is not None:
                self.split_overlay.setGeometry(self.rect())

    # --- Rendering ---
    def render_card_pixmap(self, label: str) -> QPixmap:
        scale = max(50, min(200, self.scale.value())) / 100.0
        w, h = int(160 * scale), int(220 * scale)
        radius = int(14 * scale)

        # Try to load an image by card code (e.g., AS.png, 10H.png or 0H.png)
        img = self._load_card_image(label)
        if not img.isNull():
            pm = QPixmap(w, h)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            p.drawPixmap(0, 0, img.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
            p.end()
            return pm

        # Fallback: draw a simple card with text
        pm = QPixmap(w, h)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(QColor(60, 60, 60, 160))
        pen.setWidth(max(1, int(2 * scale)))
        p.setPen(pen)
        p.setBrush(QColor(248, 244, 232, 240))
        rect = pm.rect().adjusted(2, 2, -2, -2)
        p.drawRoundedRect(rect, radius, radius)
        # Text
        f = QFont()
        f.setPointSizeF(12 * scale)
        f.setBold(True)
        p.setFont(f)
        # Suit-aware color: hearts/diamonds red, others dark
        suit = (label[-1:] if label else '').upper()
        text_color = QColor(200, 32, 32) if suit in ("H", "D") else QColor(40, 40, 40)
        p.setPen(text_color)
        text = self._pretty_card_name(label)
        text_rect = QRectF(10 * scale, 10 * scale, w - 20 * scale, h - 20 * scale)
        p.drawText(text_rect, Qt.AlignTop | Qt.AlignHCenter | Qt.TextWordWrap, text)
        p.end()
        return pm

    # --- Networking: players count ---
    def _start_players_listener(self):
        # Runs a background thread with an asyncio ws client and updates players_label
        import threading, asyncio, json
        import websockets

        def run():
            async def loop():
                uri = os.getenv("OVERLAY_WS", "ws://127.0.0.1:8080/ws")
                backoff = 1
                while True:
                    try:
                        async with websockets.connect(uri, ping_interval=20) as ws:
                            backoff = 1
                            # simple RX loop
                            while True:
                                raw = await ws.recv()
                                try:
                                    msg = json.loads(raw)
                                except Exception:
                                    continue
                                if msg.get("type") == "players":
                                    count = int(msg.get("count", 0))
                                    # Update UI on main thread
                                    QCoreApplication.postEvent(
                                        self.players_label,
                                        _SetTextEvent(f"Players: {count}")
                                    )
                    except Exception:
                        await asyncio.sleep(backoff)
                        backoff = min(8, backoff * 2)

            asyncio.run(loop())

        # Minimal custom event to set text thread-safely
        from PySide6.QtCore import QEvent

        class _SetTextEvent(QEvent):
            TYPE = QEvent.Type(QEvent.registerEventType())

            def __init__(self, text: str):
                super().__init__(self.TYPE)
                self.text = text

        # Install event filter to handle our custom event
        old_event = self.players_label.event

        def _wrapped(ev):
            if ev.type() == _SetTextEvent.TYPE:
                self.players_label.setText(ev.text)
                return True
            return old_event(ev)

        self.players_label.event = _wrapped

        t = threading.Thread(target=run, name="PlayersWs", daemon=True)
        t.start()

    def _pretty_card_name(self, code: str) -> str:
        r = code[:-1]
        s = code[-1:].upper()
        rn = {"A": "Ace", "J": "Jack", "Q": "Queen", "K": "King"}.get(r, r)
        suit_map = {"S": "\u2660", "H": "\u2665", "D": "\u2666", "C": "\u2663"}
        sn = suit_map.get(s, s)
        return f"{rn}{sn}"

    def _load_card_image(self, code: str) -> QPixmap:
        # Search for assets/cards/<code>.png (case-insensitive) and 10 as 0 variant
        base = Path(__file__).resolve().parent.parent / "assets" / "cards"
        candidates = []
        upper = code.upper()
        candidates.append(base / f"{upper}.png")
        # Deck of Cards API style uses '0' for 10
        if upper.startswith("10"):
            ten_variant = "0" + upper[2:]
            candidates.append(base / f"{ten_variant}.png")
        # lower-case variants
        candidates.append(base / f"{upper.lower()}.png")
        if upper.startswith("10"):
            candidates.append(base / f"{ten_variant.lower()}.png")
        for p in candidates:
            try:
                if p.exists():
                    pm = QPixmap(str(p))
                    if not pm.isNull():
                        return pm
            except Exception:
                continue
        return QPixmap()


class HandFanView(QWidget):
    cardClicked = Signal(int)
    cardDragRequested = Signal(int, str)
    dragActiveChanged = Signal(bool)
    reorderRequested = Signal(int, int)
    externalRequested = Signal(int, str)  # side: 'left' or 'right'

    def __init__(self, parent, pixmap_renderer):
        super().__init__(parent)
        self._cards: list[str] = []
        self._selected: int | None = None
        self._scale = 100
        self._press_pos: QPointF | None = None
        self._pixmap_renderer = pixmap_renderer
        self._hit_indices: list[int] = []
        self._hover_index: int | None = None
        self._bury_ratio = 0.70  # a bit higher so it doesn’t cover taskbar
        self.setMinimumHeight(110)
        # Reorder state
        self._reordering = False
        self._drag_from_index: int | None = None
        self._insert_index: int | None = None
        self._smooth_insert: float = 0.0
        self._target_pos_index: float = 0.0
        self._drag_pos: QPointF | None = None
        self._in_external_zone = False
        self._spirit_count = 0
        self._locked_prefix = 0  # number of crystal cards at the left
        self._spirit_icon_base: QPixmap | None = None
        # Animation timer for juicy interactions
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._on_anim_tick)

    def set_cards(self, cards: list[str]):
        self._cards = list(cards)
        self.update()

    def set_selected(self, idx: int | None):
        self._selected = idx
        self.update()

    def set_scale(self, value: int):
        self._scale = value
        self.update()

    def set_spirit_count(self, count: int):
        self._spirit_count = max(0, int(count))
        self.update()

    def set_locked_prefix(self, n: int):
        self._locked_prefix = max(0, int(n))
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            idx = self._hit_test(event.position())
            if idx is not None:
                self.cardClicked.emit(idx)
                self._press_pos = event.position()
            else:
                self._press_pos = None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        # Update live insertion marker during reorder and allow switching between reorder and external intent
        if self._reordering:
            self._drag_pos = event.position()
            self._insert_index = self._insertion_index_at(self._drag_pos)
            self._target_pos_index = self._fractional_index_at(self._drag_pos)
            # Toggle external zone by vertical position
            want_external = (self._drag_pos.y() < self.height() * 0.55)
            if want_external != self._in_external_zone:
                self._in_external_zone = want_external
                self.dragActiveChanged.emit(self._in_external_zone)
            self.update()
            super().mouseMoveEvent(event)
            return
        # Hover tracking
        hit = self._hit_test(event.position())
        if hit != self._hover_index:
            self._hover_index = hit
            self.update()

        if event.buttons() & Qt.LeftButton and self._press_pos is not None:
            delta = event.position() - self._press_pos
            if delta.manhattanLength() >= QApplication.startDragDistance():
                start_idx = self._hit_test(self._press_pos)
                if start_idx is None:
                    self._press_pos = None
                    return
                # Begin reorder mode by default; may switch to external if moved upward
                self._reordering = True
                self._drag_from_index = start_idx
                self._insert_index = self._insertion_index_at(event.position())
                self._drag_pos = event.position()
                self._target_pos_index = self._fractional_index_at(self._drag_pos)
                self._smooth_insert = float(self._target_pos_index)
                self._in_external_zone = False
                # Clear any stale hover so neighbors don't get a lift during reorder
                self._hover_index = None
                if not self._anim_timer.isActive():
                    self._anim_timer.start()
                self.update()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._reordering and self._drag_from_index is not None and self._insert_index is not None:
            src = self._drag_from_index
            if self._in_external_zone:
                # Decide side by x relative to center
                side = 'right' if event.position().x() >= self.width() / 2 else 'left'
                self.externalRequested.emit(src, side)
            else:
                dst = self._insert_index
                # Do not allow reordering crystals (locked prefix)
                if src >= self._locked_prefix:
                    self.reorderRequested.emit(src, dst)
            # reset state and hide overlay if needed
            if self._in_external_zone:
                self.dragActiveChanged.emit(False)
            self._reordering = False
            self._drag_from_index = None
            self._insert_index = None
            self._in_external_zone = False
            self.update()
            return
        super().mouseReleaseEvent(event)

    def _insertion_index_at(self, pos: QPointF) -> int:
        n = len(self._cards)
        if n == 0:
            return 0
        sample = self._pixmap_renderer("Sample")
        w, h = sample.width(), sample.height()
        step = int(w * 0.55)
        total = w + step * (max(0, n - 1))
        x0 = max(10, (self.width() - total) // 2)
        rel = pos.x() - x0
        # Round to nearest slot; clamp to [0, n]
        idx = int((rel + step / 2) // step)
        idx = max(0, min(n, idx))
        # Do not allow insertion into the locked prefix for reordering
        if idx < self._locked_prefix:
            idx = self._locked_prefix
        return idx

    def _fractional_index_at(self, pos: QPointF) -> float:
        n = float(len(self._cards))
        if n <= 0:
            return 0.0
        sample = self._pixmap_renderer("Sample")
        w = sample.width()
        step = int(w * 0.55) if w > 0 else 1
        total = w + step * (max(0, int(n) - 1))
        x0 = max(10, (self.width() - total) // 2)
        rel = (pos.x() - x0) / float(step)
        return max(0.0, min(n, rel))

    def leaveEvent(self, event):
        self._hover_index = None
        self.update()
        super().leaveEvent(event)

    def _hit_test(self, pos: QPointF):
        # Test top-most first
        for idx in reversed(self._hit_indices):
            pm = self._pixmap_renderer(self._cards[idx])
            w, h = pm.width(), pm.height()
            cx, cy, angle = self._card_transform(idx, len(self._cards), w, h)
            tr = QTransform()
            tr.translate(cx, cy)
            tr.rotate(angle)
            tr.translate(-w / 2, -h)
            inv, ok = tr.inverted()
            if ok:
                lp = inv.map(pos)
                if 0 <= lp.x() <= w and 0 <= lp.y() <= h:
                    return idx
        return None

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        n = len(self._cards)
        self._hit_indices = list(range(n))
        # Use a sample pixmap for size
        sample = self._pixmap_renderer("Sample")
        w, h = sample.width(), sample.height()
        step = int(w * 0.55)
        total = w + step * (max(0, n - 1))
        x0 = max(10, (self.width() - total) // 2)
        # Bury most of the card below the widget bottom
        base_y = self.height() + int(h * self._bury_ratio)
        max_angle = 22
        start = -min(max_angle, max_angle * (n - 1) / 7)
        end = +min(max_angle, max_angle * (n - 1) / 7)
        angles = [start + (end - start) * (i / (n - 1)) if n > 1 else 0 for i in range(n)]
        # If reordering, draw ghost + shifted neighbors with easing
        if self._reordering and self._drag_from_index is not None and self._insert_index is not None:
            drag_idx = self._drag_from_index
            target_insert = float(self._insert_index)
            # ease the smooth insert toward target
            # ease toward target fractional position under cursor
            target_insert = getattr(self, "_target_pos_index", float(self._insert_index or 0))
            self._smooth_insert += (target_insert - self._smooth_insert) * 0.25
            # Build display order excluding dragged card
            indices = [i for i in range(n) if i != drag_idx]
            # Draw neighbors into positions with a gap at smooth_insert; crystals stay fixed
            gap = max(float(self._locked_prefix), self._smooth_insert)
            # If the dragged card originated from a marked NORMAL slot, reserve that icon for the ghost
            drag_marked = (drag_idx >= self._locked_prefix) and ((drag_idx - self._locked_prefix) < self._spirit_count)
            neighbor_icon_limit = self._spirit_count - (1 if drag_marked else 0)

            # 1) Draw crystals at fixed positions [0..locked_prefix-1]
            for i in range(min(self._locked_prefix, n)):
                if i == drag_idx:
                    continue
                label = self._cards[i]
                pm = self._pixmap_renderer(label)
                angle = angles[i]
                cx = x0 + i * step + w / 2
                lift = abs(angle) * 2
                cy = base_y - lift
                p.save()
                p.translate(cx, cy)
                p.rotate(angle)
                p.translate(-w / 2, -h)
                p.drawPixmap(0, 0, pm)
                overlay = QColor(220, 40, 40, 90)
                p.fillRect(0, 0, pm.width(), pm.height(), overlay)
                p.restore()

            # 2) Draw normal neighbors packed with gap starting at locked_prefix
            normal_indices = [i for i in indices if i >= self._locked_prefix]
            for j, i in enumerate(normal_indices):
                base_pos = self._locked_prefix + j
                pos_index = base_pos if base_pos < gap else base_pos + 1
                label = self._cards[i]
                pm = self._pixmap_renderer(label)
                # Interpolate angle for fractional positions
                base_idx = int(max(0, min(n - 1, pos_index)))
                frac = max(0.0, min(1.0, pos_index - base_idx))
                a0 = angles[min(base_idx, len(angles) - 1)]
                a1 = angles[min(base_idx + 1, len(angles) - 1)]
                angle = a0 + (a1 - a0) * frac
                cx = x0 + pos_index * step + w / 2
                lift = abs(angle) * 2
                if self._selected == i:
                    lift += 28
                cy = base_y - lift
                p.save()
                p.translate(cx, cy)
                p.rotate(angle)
                p.translate(-w / 2, -h)
                p.drawPixmap(0, 0, pm)
                # draw spirit icon for leftmost NORMAL slots (skip locked_prefix)
                if pos_index >= self._locked_prefix and (pos_index - self._locked_prefix) < neighbor_icon_limit:
                    ic = self._spirit_pixmap(int(26 * (self._scale / 100)))
                    if not ic.isNull():
                        p.restore()
                        # compute bottom center in screen space
                        tr = QTransform()
                        tr.translate(cx, cy)
                        tr.rotate(angle)
                        tr.translate(-w / 2, -h)
                        top_left = tr.map(QPointF(0, 0))
                        p.save()
                        p.drawPixmap(int(top_left.x() + 6), int(top_left.y() + 6), ic)
                        p.restore()
                        p.save()
                        p.translate(cx, cy)
                        p.rotate(angle)
                        p.translate(-w / 2, -h)
                if self._selected == i:
                    pen = QPen(QColor(110, 231, 255, 200))
                    pen.setWidth(3)
                    p.setPen(pen)
                    p.drawRoundedRect(2, 2, w - 4, h - 4, 12, 12)
                p.restore()

            # Draw ghost for the dragged card
            if self._drag_pos is not None:
                pos_index = self._smooth_insert
                base_idx = int(max(0, min(n - 1, pos_index)))
                frac = max(0.0, min(1.0, pos_index - base_idx))
                a0 = angles[min(base_idx, len(angles) - 1)]
                a1 = angles[min(base_idx + 1, len(angles) - 1)]
                angle = a0 + (a1 - a0) * frac
                # Place ghost to follow cursor (bottom-center aligned near cursor)
                cx = self._drag_pos.x()
                # since we draw with bottom-center at (cx, cy), offset by half height
                cy = min(max(self._drag_pos.y() + h / 2, 0 + h * 0.6), self.height() + h * 0.2)
                label = self._cards[drag_idx]
                pm = self._pixmap_renderer(label)
                p.save()
                # slight shadow
                p.setOpacity(0.9)
                p.translate(cx, cy)
                p.rotate(angle * 0.5)
                p.translate(-w / 2, -h)
                p.drawPixmap(2, 2, pm)
                p.setOpacity(1.0)
                p.drawPixmap(0, 0, pm)
                # Keep crystal ghost red if dragging a crystal
                if drag_idx < self._locked_prefix:
                    overlay = QColor(220, 40, 40, 90)
                    p.fillRect(0, 0, pm.width(), pm.height(), overlay)
                # If the dragged card originated from a marked slot, draw icon on the ghost
                if drag_marked:
                    ic = self._spirit_pixmap(int(26 * (self._scale / 100)))
                    if not ic.isNull():
                        p.drawPixmap(6, 6, ic)
                # outline
                pen = QPen(QColor(255, 255, 255, 220))
                pen.setWidth(3)
                p.setPen(pen)
                p.drawRoundedRect(2, 2, w - 4, h - 4, 12, 12)
                p.restore()
            return

        # Normal drawing (no reorder)
        order = [i for i in range(n) if i != self._hover_index] + ([self._hover_index] if self._hover_index is not None else [])
        for i in order:
            label = self._cards[i]
            pm = self._pixmap_renderer(label)
            angle = angles[i]
            cx = x0 + i * step + w / 2
            lift = abs(angle) * 2
            if self._selected == i:
                lift += 28
            if self._hover_index == i:
                lift += int(h * 0.8)
            cy = base_y - lift
            p.save()
            p.translate(cx, cy)
            p.rotate(angle)
            p.translate(-w / 2, -h)
            p.drawPixmap(0, 0, pm)
            # Red hue overlay for crystal cards (locked prefix)
            if i < self._locked_prefix:
                overlay = QColor(220, 40, 40, 90)
                p.fillRect(0, 0, pm.width(), pm.height(), overlay)
            # spirit icon at top-left inside the card for leftmost slots
            if i >= self._locked_prefix and (i - self._locked_prefix) < self._spirit_count:
                ic = self._spirit_pixmap(int(26 * (self._scale / 100)))
                if not ic.isNull():
                    p.restore()
                    tr = QTransform()
                    tr.translate(cx, cy)
                    tr.rotate(angle)
                    tr.translate(-w / 2, -h)
                    top_left = tr.map(QPointF(0, 0))
                    p.save()
                    p.drawPixmap(int(top_left.x() + 6), int(top_left.y() + 6), ic)
                    p.restore()
                    p.save()
                    p.translate(cx, cy)
                    p.rotate(angle)
                    p.translate(-w / 2, -h)
            if self._selected == i:
                pen = QPen(QColor(110, 231, 255, 220))
                pen.setWidth(3)
                p.setPen(pen)
                p.drawRoundedRect(2, 2, w - 4, h - 4, 12, 12)
            p.restore()

        # insertion marker hidden; ghost serves as feedback

    def _on_anim_tick(self):
        # Drive smooth reordering visuals
        if self._reordering:
            # snap close to target to avoid preview/outcome mismatch at extremes
            if self._insert_index is not None:
                target = float(self._insert_index)
                if abs(self._smooth_insert - target) < 0.15:
                    self._smooth_insert = target
            self.update()
            return
        # stop timer when idle
        self._anim_timer.stop()

    # external drag is simulated; Split overlay visibility is driven via dragActiveChanged

    def _card_transform(self, i: int, n: int, w: int, h: int):
        step = int(w * 0.55)
        total = w + step * (max(0, n - 1))
        x0 = max(10, (self.width() - total) // 2)
        max_angle = 22
        start = -min(max_angle, max_angle * (n - 1) / 7)
        end = +min(max_angle, max_angle * (n - 1) / 7)
        angle = start + (end - start) * (i / (n - 1)) if n > 1 else 0
        cx = x0 + i * step + w / 2
        lift = abs(angle) * 2
        if self._selected == i:
            lift += 28
        base_y = self.height() + int(h * self._bury_ratio)
        cy = base_y - lift
        return cx, cy, angle

    def _spirit_pixmap(self, scale_px: int) -> QPixmap:
        # Load from assets/spirit.png if available; else draw a simple badge
        if self._spirit_icon_base is None:
            try:
                base = Path(__file__).resolve().parent.parent / "assets" / "spirit.png"
                if base.exists():
                    pm = QPixmap(str(base))
                    if not pm.isNull():
                        self._spirit_icon_base = pm
            except Exception:
                self._spirit_icon_base = None
        if self._spirit_icon_base is not None and not self._spirit_icon_base.isNull():
            return self._spirit_icon_base.scaled(scale_px, scale_px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        # Fallback: draw a small purple badge with a white star
        s = max(18, int(scale_px))
        pm = QPixmap(s, s)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setBrush(QColor(140, 80, 200, 230))
        p.setPen(QPen(QColor(230, 210, 255, 220)))
        p.drawEllipse(1, 1, s - 2, s - 2)
        # star
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 235))
        cx, cy, r = s / 2, s / 2, s * 0.32
        from math import sin, cos, pi
        pts = []
        for k in range(10):
            ang = -pi / 2 + k * pi / 5
            rad = r if k % 2 == 0 else r * 0.45
            pts.append(QPointF(cx + cos(ang) * rad, cy + sin(ang) * rad))
        from PySide6.QtGui import QPolygonF
        p.drawPolygon(QPolygonF(pts))
        p.end()
        return pm


class TrashArea(QWidget):
    trashDropped = Signal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._hover = False
        self.setFixedSize(96, 96)

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat("application/x-card") and event.mimeData().hasFormat("application/x-card-index"):
            self._hover = True
            self.update()
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._hover = False
        self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        md = event.mimeData()
        try:
            label = bytes(md.data("application/x-card")).decode("utf-8")
            index = int(bytes(md.data("application/x-card-index")).decode("utf-8"))
        except Exception:
            event.ignore()
            return
        self._hover = False
        self.update()
        self.trashDropped.emit(index, label)
        event.acceptProposedAction()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        rect = self.rect().adjusted(6, 6, -6, -6)
        bg = QColor(255, 80, 80, 35 if not self._hover else 110)
        border = QColor(255, 80, 80, 170)
        p.setBrush(bg)
        pen = QPen(border)
        pen.setWidth(1 if not self._hover else 2)
        p.setPen(pen)
        p.drawEllipse(rect)
        p.setPen(border)
        f = QFont()
        f.setBold(False)
        p.setFont(f)
        p.drawText(self.rect(), Qt.AlignCenter, "THROW")


class PlayArea(QWidget):
    playDropped = Signal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._hover = False
        self.setFixedSize(96, 96)

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat("application/x-card") and event.mimeData().hasFormat("application/x-card-index"):
            self._hover = True
            self.update()
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._hover = False
        self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        md = event.mimeData()
        try:
            label = bytes(md.data("application/x-card")).decode("utf-8")
            index = int(bytes(md.data("application/x-card-index")).decode("utf-8"))
        except Exception:
            event.ignore()
            return
        self._hover = False
        self.update()
        self.playDropped.emit(index, label)
        event.acceptProposedAction()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        rect = self.rect().adjusted(6, 6, -6, -6)
        bg = QColor(80, 140, 255, 35 if not self._hover else 110)
        border = QColor(80, 140, 255, 170)
        p.setBrush(bg)
        pen = QPen(border)
        pen.setWidth(1 if not self._hover else 2)
        p.setPen(pen)
        p.drawEllipse(rect)
        p.setPen(border)
        f = QFont()
        f.setBold(False)
        p.setFont(f)
        p.drawText(self.rect(), Qt.AlignCenter, "PLAY")


class SplitDropOverlay(QWidget):
    dropPlay = Signal(int, str)
    dropTrash = Signal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._hover_side = None  # 'left' or 'right'
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

    def dragEnterEvent(self, event):
        md = event.mimeData()
        if md.hasFormat("application/x-card") and md.hasFormat("application/x-card-index"):
            event.acceptProposedAction()
            self._update_hover(event.position().x())
            self.update()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self._update_hover(event.position().x())
        self.update()
        event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._hover_side = None
        self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        md = event.mimeData()
        try:
            label = bytes(md.data("application/x-card")).decode("utf-8")
            index = int(bytes(md.data("application/x-card-index")).decode("utf-8"))
        except Exception:
            event.ignore()
            return
        side = 'right' if event.position().x() >= self.width() / 2 else 'left'
        if side == 'left':
            self.dropTrash.emit(index, label)
        else:
            self.dropPlay.emit(index, label)
        event.acceptProposedAction()

    def _update_hover(self, x):
        self._hover_side = 'right' if x >= self.width() / 2 else 'left'

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        mid = w // 2
        # Left (throw)
        left_bg = QColor(255, 200, 200, 10  if self._hover_side != 'left' else 60)
        left_border = QColor(255, 200, 200, 140)
        p.fillRect(0, 0, mid, h, left_bg)
        # Right (play)
        right_bg = QColor(200, 255, 200, 10  if self._hover_side != 'right' else 60)
        right_border = QColor(200, 255, 200, 140)
        p.fillRect(mid, 0, w - mid, h, right_bg)
        # Separator
        sep_pen = QPen(QColor(255, 255, 255, 100))
        sep_pen.setWidth(1)
        p.setPen(sep_pen)
        p.drawLine(mid, 0, mid, h)
        # Labels
        f = QFont()
        f.setBold(True)
        f.setPointSize(max(12, int(h * 0.028)))
        p.setFont(f)
        # Left text
        p.setPen(left_border)
        p.drawText(0, 0, mid, h, Qt.AlignCenter, "THROW")
        # Right text
        p.setPen(right_border)
        p.drawText(mid, 0, w - mid, h, Qt.AlignCenter, "PLAY")


class DeckButton(QWidget):
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hover = False
        self._scale = 100
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.setFixedSize(140, 200)
        # Animation state
        from PySide6.QtCore import QTimer
        self._pulse = 0.0
        self._pulse_up = True
        self._burst_t = 0  # ms left
        self._burst_text = "+1"
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._on_tick)

    def set_scale(self, value: int):
        self._scale = max(50, min(200, int(value)))
        w = int(140 * self._scale / 100)
        h = int(200 * self._scale / 100)
        self.setFixedSize(w, h)
        self.update()

    def enterEvent(self, event):
        self._hover = True
        if not self._timer.isActive():
            self._timer.start()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        # Keep timer running if burst active; else stop
        if self._burst_t <= 0 and self._timer.isActive():
            self._timer.stop()
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
            # trigger a small burst; actual draw will be handled by parent
            self.trigger_burst("+1")
            return
        super().mousePressEvent(event)

    def trigger_burst(self, text: str = "+1"):
        self._burst_text = text
        self._burst_t = 600  # ms
        if not self._timer.isActive():
            self._timer.start()
        self.update()

    def _on_tick(self):
        # Pulse oscillation
        if self._hover:
            step = 0.04
            self._pulse = max(0.0, min(1.0, self._pulse + (step if self._pulse_up else -step)))
            if self._pulse >= 1.0:
                self._pulse_up = False
            elif self._pulse <= 0.0:
                self._pulse_up = True
        else:
            # decay
            self._pulse *= 0.85
            if self._pulse < 0.01:
                self._pulse = 0.0
        # Burst countdown
        if self._burst_t > 0:
            self._burst_t = max(0, self._burst_t - 16)
        elif not self._hover:
            # nothing to animate
            self._timer.stop()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        # Draw a stacked deck visualization
        base_rect = QRectF(0, 0, w * 0.7, h * 0.85)
        base_rect.moveLeft(w * 0.15)
        base_rect.moveTop(h * 0.08)
        # subtle shadow cards
        for i, a in enumerate([6, 3, 0]):
            p.save()
            p.translate(-i * 4, i * 4)
            pen = QPen(QColor(0, 0, 0, 60))
            p.setPen(pen)
            p.setBrush(QColor(240, 240, 240, 220))
            p.drawRoundedRect(base_rect, 12, 12)
            p.restore()
        # top card highlight on hover
        pen = QPen(QColor(110, 231, 255, 220 if self._hover else 140))
        pen.setWidth(2)
        p.setPen(pen)
        p.setBrush(QColor(255, 255, 255, 235))
        p.drawRoundedRect(base_rect, 12, 12)
        # Soft outer glow pulse
        if self._pulse > 0.0:
            glow = QPen(QColor(110, 231, 255, int(120 * self._pulse)))
            glow.setWidth(6)
            p.setPen(glow)
            p.setBrush(Qt.NoBrush)
            grown = QRectF(base_rect)
            grown.adjust(-4, -4, 4, 4)
            p.drawRoundedRect(grown, 14, 14)
        # label
        f = QFont()
        f.setBold(True)
        f.setPointSize(max(10, int(14 * self._scale / 100)))
        p.setFont(f)
        p.setPen(QColor(40, 40, 40))
        p.drawText(self.rect(), Qt.AlignCenter, "DRAW\nA CARD")
        # +1 burst animation
        if self._burst_t > 0:
            t = 1.0 - (self._burst_t / 600.0)
            alpha = int(255 * (1.0 - t))
            dy = int(-30 * t)
            p.setPen(QColor(110, 231, 255, alpha))
            bf = QFont()
            bf.setBold(True)
            bf.setPointSize(max(10, int(16 * self._scale / 100)))
            p.setFont(bf)
            r = self.rect()
            r.translate(0, dy - int(h * 0.15))
            p.drawText(r, Qt.AlignHCenter | Qt.AlignTop, self._burst_text)


class FlyingCard(QWidget):
    def __init__(self, parent, pix: QPixmap, start: QPointF, end: QPointF, end_angle: float = 0.0, duration_ms: int = 500):
        super().__init__(parent)
        self._pm = pix
        self._start = QPointF(start)
        self._end = QPointF(end)
        self._angle_end = float(end_angle)
        self._t = 0
        self._dur = max(100, int(duration_ms))
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setGeometry(parent.rect())
        from PySide6.QtCore import QTimer
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self.show()
        self.raise_()

    def _tick(self):
        self._t = min(self._dur, self._t + 16)
        if self._t >= self._dur:
            self._timer.stop()
            self.deleteLater()
        self.update()

    def _ease(self, u: float) -> float:
        # smooth cubic ease-in-out
        return 3 * u * u - 2 * u * u * u

    def paintEvent(self, event):
        if self._pm.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        u = self._ease(self._t / self._dur)
        cx = self._start.x() + (self._end.x() - self._start.x()) * u
        cy = self._start.y() + (self._end.y() - self._start.y()) * u
        angle = self._angle_end * u
        scale = 0.75 + 0.25 * u
        opacity = 0.9
        p.setOpacity(opacity)
        p.translate(cx, cy)
        p.rotate(angle)
        p.scale(scale, scale)
        w, h = self._pm.width(), self._pm.height()
        p.translate(-w / 2, -h)
        p.drawPixmap(0, 0, self._pm)
        p.end()


class TokensRail(QWidget):
    strengthClicked = Signal()
    agilityRequested = Signal()
    agilityChosen = Signal(str)
    spiritClicked = Signal()
    socialRequested = Signal()
    socialChosen = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._strength = 0
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedWidth(140)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        title = QLabel("Tokens", self)
        layout.addWidget(title, 0, alignment=Qt.AlignHCenter)

        self.strength_btn = QPushButton("Strength (0)", self)
        self.strength_btn.setObjectName("tokenStrength")
        self.strength_btn.clicked.connect(self._on_strength)
        self.strength_btn.setIcon(self._chip_icon("S", QColor(220, 80, 80)))
        self.strength_btn.setIconSize(QSize(22, 22))
        layout.addWidget(self.strength_btn, 0)

        self.agility_btn = QPushButton("Agility (0)", self)
        self.agility_btn.setObjectName("tokenAgility")
        self.agility_btn.clicked.connect(self._on_agility)
        self.agility_btn.setIcon(self._chip_icon("A", QColor(80, 160, 240)))
        self.agility_btn.setIconSize(QSize(22, 22))
        layout.addWidget(self.agility_btn, 0)

        self.spirit_btn = QPushButton("Spirit (0)", self)
        self.spirit_btn.setObjectName("tokenSpirit")
        self.spirit_btn.clicked.connect(lambda: self.spiritClicked.emit())
        self.spirit_btn.setIcon(self._chip_icon("?", QColor(160, 80, 210)))
        self.spirit_btn.setIconSize(QSize(22, 22))
        layout.addWidget(self.spirit_btn, 0)

        self.social_btn = QPushButton("Social", self)
        self.social_btn.setObjectName("tokenSocial")
        self.social_btn.clicked.connect(lambda: self.socialRequested.emit())
        self.social_btn.setIcon(self._chip_icon("S", QColor(30, 160, 120)))
        self.social_btn.setIconSize(QSize(22, 22))
        layout.addWidget(self.social_btn, 0)

        layout.addStretch(1)

    def set_strength(self, count: int):
        self._strength = max(0, int(count))
        self.strength_btn.setText(f"Strength ({self._strength})")
        self.strength_btn.setEnabled(self._strength > 0)

    def _on_strength(self):
        self.strengthClicked.emit()

    def set_agility(self, count: int):
        self._agility = max(0, int(count))
        self.agility_btn.setText(f"Agility ({self._agility})")
        self.agility_btn.setEnabled(self._agility > 0)

    def _on_agility(self):
        # Request overlay to validate selection; overlay will call open_agility_menu
        self.agilityRequested.emit()

    def set_spirit_enabled(self, enabled: bool):
        self.spirit_btn.setEnabled(bool(enabled))

    def set_spirit(self, count: int):
        self._spirit_tokens = max(0, int(count))
        self.spirit_btn.setText(f"Spirit ({self._spirit_tokens})")

    def set_social(self, count: int):
        self._social_tokens = max(0, int(count))
        self.social_btn.setText(f"Social ({self._social_tokens})")
        self.social_btn.setEnabled(self._social_tokens > 0)

    def _chip_icon(self, text: str, bg: QColor) -> QIcon:
        pm = QPixmap(24, 24)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        # circle background
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawEllipse(1, 1, 22, 22)
        # letter
        f = QFont()
        f.setBold(True)
        f.setPointSize(12)
        p.setFont(f)
        p.setPen(QColor(255, 255, 255))
        p.drawText(pm.rect(), Qt.AlignCenter, text)
        p.end()
        return QIcon(pm)

    def _icon_for(self, text: str, color: QColor) -> QIcon:
        pm = QPixmap(24, 24)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        f = QFont()
        f.setBold(True)
        f.setPointSize(14)
        p.setFont(f)
        p.setPen(color)
        p.drawText(pm.rect(), Qt.AlignCenter, text)
        p.end()
        return QIcon(pm)

    def open_agility_menu(self):
        menu = QMenu(self)
        # Suits only (no colors)
        act_hearts = menu.addAction(self._icon_for("?", QColor(220, 40, 40)), "Hearts")
        act_diamonds = menu.addAction(self._icon_for("?", QColor(220, 40, 40)), "Diamonds")
        act_clubs = menu.addAction(self._icon_for("?", QColor(30, 30, 30)), "Clubs")
        act_spades = menu.addAction(self._icon_for("?", QColor(30, 30, 30)), "Spades")
        # Open menu to the right of the Agility button
        pos = self.agility_btn.mapToGlobal(self.agility_btn.rect().topRight())
        chosen = menu.exec(pos)
        if chosen == act_spades:
            self.agilityChosen.emit("S")
        elif chosen == act_hearts:
            self.agilityChosen.emit("H")
        elif chosen == act_diamonds:
            self.agilityChosen.emit("D")
        elif chosen == act_clubs:
            self.agilityChosen.emit("C")

    def open_social_menu(self):
        menu = QMenu(self)
        action_map = {}
        suits = [
            ("Hearts", "H", QColor(220,40,40), "?"),
            ("Diamonds", "D", QColor(220,40,40), "?"),
            ("Clubs", "C", QColor(30,30,30), "?"),
            ("Spades", "S", QColor(30,30,30), "?"),
        ]
        ranks = ["A"] + [str(i) for i in range(2, 11)] + ["J", "Q", "K"]
        for title, s, col, sym in suits:
            sub = menu.addMenu(title)
            sub.setIcon(self._icon_for(sym, col))
            for r in ranks:
                act = sub.addAction(r)
                action_map[act] = f"{r}{s}"
        pos = self.social_btn.mapToGlobal(self.social_btn.rect().topRight())
        chosen = menu.exec(pos)
        if chosen in action_map:
            self.socialChosen.emit(action_map[chosen])


class AdminBackdrop(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        # strong dark veil (no text)
        p.fillRect(self.rect(), QColor(0, 0, 0, 180))
        p.end()


class AdminPanel(QFrame):
    def __init__(self, overlay: 'OverlayWindow'):
        super().__init__(overlay)
        self._overlay = overlay
        self.setFrameShape(QFrame.StyledPanel)
        self.setStyleSheet("QFrame { background: rgba(20,20,20,0.55); border: 1px solid rgba(255,255,255,0.18); border-radius: 8px; }")
        self.setFixedWidth(250)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        title = QLabel("Admin Panel", self)
        lay.addWidget(title)

        # Hand section
        hand_title = QLabel("Hand", self)
        lay.addWidget(hand_title)
        btn_add = QPushButton("Add Card", self)
        btn_add.clicked.connect(lambda: self._open_add_menu(as_crystal=False))
        lay.addWidget(btn_add)
        btn_addc = QPushButton("Add Crystal", self)
        btn_addc.clicked.connect(lambda: self._open_add_menu(as_crystal=True))
        lay.addWidget(btn_addc)

        # Tokens section
        tok_title = QLabel("Tokens", self)
        lay.addWidget(tok_title)
        self.spn_strength = QSpinBox(self)
        self.spn_strength.setRange(0, 99)
        self.spn_strength.setPrefix("Strength: ")
        lay.addWidget(self.spn_strength)
        self.spn_agility = QSpinBox(self)
        self.spn_agility.setRange(0, 99)
        self.spn_agility.setPrefix("Agility: ")
        lay.addWidget(self.spn_agility)
        self.spn_spirit = QSpinBox(self)
        self.spn_spirit.setRange(0, 99)
        self.spn_spirit.setPrefix("Spirit: ")
        lay.addWidget(self.spn_spirit)
        self.spn_social = QSpinBox(self)
        self.spn_social.setRange(0, 99)
        self.spn_social.setPrefix("Social: ")
        lay.addWidget(self.spn_social)

        # Hook updates
        for spn, key in [
            (self.spn_strength, 'strength'),
            (self.spn_agility, 'agility'),
            (self.spn_spirit, 'spirit'),
            (self.spn_social, 'social'),
        ]:
            spn.valueChanged.connect(lambda v, k=key: self._on_tokens_changed(k, v))

        lay.addSpacing(8)
        rm = QPushButton("Remove Selected", self)
        rm.clicked.connect(self._overlay._admin_remove_selected)
        lay.addWidget(rm)

        lay.addStretch(1)

    def sync_from_state(self):
        self.spn_strength.setValue(self._overlay._token_strength)
        self.spn_agility.setValue(self._overlay._token_agility)
        self.spn_spirit.setValue(self._overlay._token_spirit)
        self.spn_social.setValue(self._overlay._token_social)

    def _on_tokens_changed(self, which: str, value: int):
        if which == 'strength':
            self._overlay._admin_set_tokens(strength=value)
        elif which == 'agility':
            self._overlay._admin_set_tokens(agility=value)
        elif which == 'spirit':
            self._overlay._admin_set_tokens(spirit=value)
        elif which == 'social':
            self._overlay._admin_set_tokens(social=value)

    def _open_add_menu(self, as_crystal: bool):
        menu = QMenu(self)
        action_map = {}
        suits = [
            ("Hearts", "H", QColor(220,40,40), "?"),
            ("Diamonds", "D", QColor(220,40,40), "?"),
            ("Clubs", "C", QColor(30,30,30), "?"),
            ("Spades", "S", QColor(30,30,30), "?"),
        ]
        ranks = ["A"] + [str(i) for i in range(2, 11)] + ["J", "Q", "K"]
        for title, s, col, sym in suits:
            sub = menu.addMenu(title)
            sub.setIcon(self._overlay.tokens_rail._icon_for(sym, col))
            for r in ranks:
                act = sub.addAction(r)
                action_map[act] = f"{r}{s}"
        pos = self.mapToGlobal(self.rect().center())
        chosen = menu.exec(pos)
        if chosen in action_map:
            self._overlay._admin_add_card(action_map[chosen], as_crystal=as_crystal, where='selected')


