from PyQt5.QtWidgets import QWidget, QPushButton, QLabel, QSlider, QStyle, QSystemTrayIcon, QMenu, QAction, QWidgetAction, QHBoxLayout, QSizePolicy
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QIcon, QFontMetrics

class ClickableSlider(QSlider):
	def mousePressEvent(self, event):
		if event.button() == Qt.LeftButton:
			# 計算滑鼠點擊位置在整體長度的比例
			value = QStyle.sliderValueFromPosition(
				self.minimum(), self.maximum(), event.x(), self.width()
			)
			self.setValue(value)
			self.sliderMoved.emit(value)  # 觸發移動訊號
		super().mousePressEvent(event)

class TrayIcon(QSystemTrayIcon):
	def __init__(self, icon_path, parent=None):
		super().__init__(QIcon(icon_path), parent)
		self.setToolTip("YouTube 音樂播放器 - 正在背景播放")

		self.tray_menu = QMenu()

		# 顯示資訊
		self.status_action = QAction("🎵 無播放歌曲")
		self.status_action.setEnabled(False)  # 不可點擊


		# 播放控制項目
		self.play_action = QAction("▶️ 播放")
		self.pause_action = QAction("⏯️ 暫停")
		self.prev_action = QAction("⏭️ 上一首")
		self.next_action = QAction("⏮️ 下一首")
		self.loop_action = QAction("🔁 循環播放：關")
		self.shuffle_action = QAction("🔀 隨機播放")
		self.lyrics_action = QAction("📄 查詢歌詞")


		# 音量區塊：滑桿 + 數值顯示 + 靜音按鈕
		volume_widget = QWidget()
		volume_layout = QHBoxLayout(volume_widget)
		volume_layout.setContentsMargins(8, 2, 8, 2)

		# 🔇 靜音按鈕（實體按鈕嵌入 layout）
		self.mute_button = QPushButton("🔇")
		self.mute_button.setFixedSize(24, 24)
		self.mute_button.setCheckable(True)
		self.mute_button.setToolTip("靜音 / 取消靜音")

		volume_layout.addWidget(self.mute_button)

		# 原本的音量滑桿
		self.volume_slider = QSlider(Qt.Horizontal)
		self.volume_slider.setRange(0, 100)
		self.volume_slider.setValue(70)
		self.volume_slider.setFixedWidth(100)
		self.volume_slider.setToolTip("音量調整")

		# 原本的音量數值標籤
		self.volume_label = QLabel("70")
		self.volume_label.setFixedWidth(30)

		self.volume_slider.valueChanged.connect(
			lambda val: self.volume_label.setText(str(val))
		)

		# 加入原有部件
		volume_layout.addWidget(self.volume_slider)
		volume_layout.addWidget(self.volume_label)

		# 加到托盤選單
		volume_widget_action = QWidgetAction(self.tray_menu)
		volume_widget_action.setDefaultWidget(volume_widget)


		# 其他功能
		self.restore_action = QAction("還原視窗")
		self.quit_action = QAction("結束程式")

		# 加入選單
		self.tray_menu.insertAction(self.play_action, self.status_action)  # 插入到最上方
		self.tray_menu.addAction(self.play_action)
		self.tray_menu.addAction(self.pause_action)
		self.tray_menu.addSeparator()
		self.tray_menu.addAction(self.prev_action)
		self.tray_menu.addAction(self.next_action)
		self.tray_menu.addSeparator()
		self.tray_menu.addAction(self.loop_action)
		self.tray_menu.addAction(self.shuffle_action)
		self.tray_menu.addAction(self.lyrics_action)
		self.tray_menu.addSeparator()
		self.tray_menu.addAction(volume_widget_action)  # 音量滑桿
		self.tray_menu.addSeparator()
		self.tray_menu.addAction(self.restore_action)
		self.tray_menu.addAction(self.quit_action)
		

		self.setContextMenu(self.tray_menu)

		

		# 連接訊號（假設 parent 有對應的方法）
		if parent:
			self.play_action.triggered.connect(parent.play_music)
			self.pause_action.triggered.connect(parent.toggle_pause)
			self.prev_action.triggered.connect(parent.play_prev)
			self.next_action.triggered.connect(parent.play_next)
			self.loop_action.triggered.connect(parent.toggle_loop)
			self.shuffle_action.triggered.connect(parent.toggle_shuffle)
			self.lyrics_action.triggered.connect(parent.search_lyrics)
			self.restore_action.triggered.connect(parent.showNormal)
			self.quit_action.triggered.connect(parent.quit_app)
			self.volume_slider.valueChanged.connect(parent.change_volume)
			self.mute_button.clicked.connect(parent.toggle_mute) 

		self.activated.connect(self.on_activated)

	def on_activated(self, reason):
		if reason == QSystemTrayIcon.DoubleClick and self.parent():
			self.parent().showNormal()
			self.parent().activateWindow()


	def update_status(self, title, current_time, total_time):
		self.status_action.setText(f"🎵 {title}  ⏱ {current_time}/{total_time}")

	def update_playing_state(self, is_playing: bool):
		if is_playing:
			self.pause_action.setText("⏯️ 暫停")
		else:
			self.pause_action.setText("⏯️ 繼續")

	def update_mute_state(self, is_muted: bool):
		if is_muted:
			self.mute_button.setText("🔇")
		else:
			self.mute_button.setText("🔊")

class MarqueeLabel(QLabel):
	def __init__(self, text='', parent=None):
		super().__init__(text, parent)
		self.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
		self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
		self.setMinimumWidth(50)
		self.offset = 0
		self.timer = QTimer(self)
		self.timer.timeout.connect(self.scrollText)
		self.fullText = text
		self.scrolling = False
		self.setText(text)

	def setText(self, text):
		self.fullText = text
		self.offset = 0
		self.timer.stop()
		self.scrolling = False

		# 立即檢查是否需要滾動
		self.checkScrolling()
		super().setText(text)

	def checkScrolling(self):
		metrics = QFontMetrics(self.font())
		text_width = metrics.width(self.fullText)

		if text_width > self.width():
			self.timer.start(300)
			self.scrolling = True
		else:
			self.timer.stop()
			self.scrolling = False
			super().setText(self.fullText)

	def scrollText(self):
		if not self.scrolling:
			return
		text = self.fullText + "     "
		self.offset = (self.offset + 1) % len(text)
		super().setText(text[self.offset:] + text[:self.offset])

	def resizeEvent(self, event):
		# 視窗改變時重新判斷是否需要滾動
		self.checkScrolling()
		super().resizeEvent(event)

class SongItemWidget(QWidget):
	def __init__(self, index, title, parent=None):
		super().__init__(parent)
		self.index = index
		self.title = title

		layout = QHBoxLayout(self)
		layout.setContentsMargins(2, 2, 2, 2)

		self.btn_up = QPushButton("⬆️")
		self.btn_up.setFixedWidth(36)

		self.btn_down = QPushButton("⬇️")
		self.btn_down.setFixedWidth(36)
		
		self.btn_delete = QPushButton("🗑️")
		self.btn_delete.setFixedWidth(36)

		self.btn_more = QPushButton("⋯")
		self.btn_more.setFixedWidth(36)

		self.label = QLabel(f"{index+1}. {title}")

		layout.addWidget(self.btn_up)
		layout.addWidget(self.btn_down)
		layout.addWidget(self.btn_delete)
		layout.addWidget(self.btn_more)
		layout.addWidget(self.label)

