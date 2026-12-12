import sys
import random
import os
import vlc
import json

import PyQt5

from managers.ComponentManager import TrayIcon, ClickableSlider, SongItemWidget, MarqueeLabel
from managers.ThreadManager import MusicPlayerThread, DownloadThread, VlcStatusWorker
from managers.DialogManager import SearchResultsDialog, EditSongsDialog, GeminiSettingsDialog, LyricsDialog, PlaylistSearchDialog, ExportPlaylistDialog, SettingsDialog, PlaylistLoader
from managers.LyricsManager import GeminiLyricsWorker
from managers.DataManager import CONFIG_FILE, SCRIPT_DIR
from managers.LogManager import log

# 1. 取得 PyQt5 套件的安裝路徑
pyqt_path = os.path.dirname(PyQt5.__file__)

# 2. 組合出正確的插件路徑
# PyQt5 的插件通常藏在 site-packages/PyQt5/Qt5/plugins
plugin_path = os.path.join(pyqt_path, 'Qt5', 'plugins', 'platforms')

# 3. 強制設定環境變數
os.environ['QT_QPA_PLATFORM_PLUGIN_PATH'] = plugin_path

# --- 測試：確保路徑是真的存在的 ---
if not os.path.exists(os.path.join(plugin_path, 'qwindows.dll')):
	print(f"⚠️ 警告：找不到 qwindows.dll，路徑可能不正確：{plugin_path}")
else:
	print(f"✅ 成功鎖定 Qt 插件路徑")


from PyQt5.QtWidgets import QApplication, QWidget, QPushButton, QLineEdit, QListWidget, QLabel, QGridLayout, QSystemTrayIcon, QMenu, QAction, QHBoxLayout, QMessageBox, QDialog, QListWidgetItem, QFileDialog, QProgressDialog
from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QIcon, QCursor


vlc_args = [
	# --- 音訊輸出與音量控制 ---
	"--aout=directsound",     
	"--volume-step=1",        
	"--no-video",
	
	# --- 網路防卡死設定 (記得一定要拆開！) ---
	"--network-caching=5000", # 建議稍微加大到 5000 毫秒比較穩
	"--http-reconnect",
	
	# --- 音量自動平衡 (二選一，建議先試試方法 A) ---
	
	# 方法 A：使用 VLC 內建的簡單「音量標準化 (Volume Normalizer)」
	# 這個比 compressor 簡單粗暴，會自動把太小聲的拉大，太大聲的壓下去
	"--audio-filter=normvol",
	"--norm-max-level=2.0",   # 增強級別，數字越大提昇越多 (預設是 2.0，可以調成 3.0 或 4.0 試試)
]


class YouTubePlayer(QWidget):
	end_signal = pyqtSignal()
	error_signal = pyqtSignal()

	def apply_custom_theme(self):
		self.setStyleSheet("""
		QWidget {
			background-color: #1e1e2f;
			color: #ffffff;
			font-family: "Microsoft JhengHei";
			font-size: 14px;
		}
		QPushButton {
			background-color: #2e2e3f;
			border: 1px solid #555;
			border-radius: 6px;
			padding: 6px;
		}
		QPushButton:hover {
			background-color: #3e3e5f;
		}
		QPushButton:pressed {
			background-color: #5e5e7f;
		}
		QLineEdit, QListWidget {
			background-color: #2a2a3a;
			border: 1px solid #555;
			border-radius: 4px;
			padding: 4px;
		}
		QSlider::groove:horizontal {
			background: #444;
			height: 6px;
			border-radius: 3px;
		}
		QSlider::handle:horizontal {
			background: #ff8c00;
			width: 14px;
			margin: -4px 0;
			border-radius: 7px;
		}
		QListWidget::item:selected {
		background-color: #0078d7;   /* 高亮底色 */
		color: white;                /* 字體顏色 */
		font-weight: bold;           /* 粗體 */
	}
	""")


	def __init__(self):
		super().__init__()
		log.info("Main", "播放器初始化")
		self.setWindowTitle("YouTube 音樂播放器")
		self.setGeometry(300, 200, 500, 550)
		icon_path = "icon.ico"
		self.setWindowIcon(QIcon(icon_path))


		self.tray_icon = TrayIcon(icon_path, self)
		self.tray_icon.show()


		self.playlist = []
		self.current_index = 0
		self.playlist_length = 0
		self.loop = False
		self.instance = vlc.Instance(vlc_args)
		self.player = self.instance.media_player_new()


		self.event_manager = self.player.event_manager()
		self.event_manager.event_attach(
			vlc.EventType.MediaPlayerEndReached,
			lambda event: self.end_signal.emit()
		)
		self.end_signal.connect(self.handle_media_end)
		self.event_manager.event_attach(
			vlc.EventType.MediaPlayerEncounteredError,
			lambda event: self.error_signal.emit()
		)
		self.error_signal.connect(self.on_vlc_error)

		
		self.temp_filepath = None
		self.seeking = False
		self.is_handling_end = False
		self.last_current = 0
		self.last_length = 0
		self.max_retries = 2          # 預設重試次數，啟動時會被設定檔覆蓋
		self.retry_count = 0          # 目前這首歌已重試幾次
		self.consecutive_skips = 0
		self.is_handling_error = False
		self.watchdog = QTimer(self)
		self.watchdog.setSingleShot(True)
		self.watchdog.timeout.connect(self.on_watchdog_timeout)


		self.init_ui()
		self.apply_custom_theme()

		# 不再使用 QTimer 來呼叫 update_status
		self.status_worker = VlcStatusWorker(self.player)
		# 將信號連接到你的更新函式
		self.status_worker.status_updated.connect(self.update_status)
		# 開始執行緒
		self.status_worker.start()
		log.info("Main", "VLC 狀態監控執行緒已啟動")

		# 載入預設設定 (音量與歌單詢問)
		QTimer.singleShot(500, self.load_default_settings)


	def init_ui(self):
		layout = QGridLayout()

		# 建立一個橫向容器來放 QLineEdit 和瀏覽按鈕
		input_layout = QHBoxLayout()

		# 原本的網址輸入欄位
		self.url_input = QLineEdit()
		self.url_input.setPlaceholderText("輸入 YouTube 網址或播放清單網址")
		input_layout.addWidget(self.url_input)

		# 新增「瀏覽」按鈕
		self.browse_button = QPushButton("📂 瀏覽")
		self.browse_button.clicked.connect(self.browse_local_file)
		input_layout.addWidget(self.browse_button)

		# 把整個橫向區塊加到主 layout 上（佔一列）
		layout.addLayout(input_layout, 0, 0)  # ⬅️ 第 0 行、橫跨三欄


		# 第一列按鈕
		self.load_button = QPushButton("🔍 搜尋")
		self.load_button.clicked.connect(self.load_playlist)
		layout.addWidget(self.load_button, 0, 1)

		self.play_button = QPushButton("▶️ 播放")
		self.play_button.clicked.connect(self.play_music)
		layout.addWidget(self.play_button, 0, 2)

		self.pause_button = QPushButton("⏯️ 暫停")
		self.pause_button.clicked.connect(self.toggle_pause)
		layout.addWidget(self.pause_button, 1, 0)

		# 第二列按鈕
		self.prev_button = QPushButton("⏮️ 上一首")
		self.prev_button.clicked.connect(self.play_prev)
		layout.addWidget(self.prev_button, 1, 1)

		self.next_button = QPushButton("⏭️ 下一首")
		self.next_button.clicked.connect(self.play_next)
		layout.addWidget(self.next_button, 1, 2)


		# 第三列按鈕
		self.loop_button = QPushButton("🔁 循環播放：🟥")
		self.loop_button.clicked.connect(self.toggle_loop)
		layout.addWidget(self.loop_button, 2, 0)

		self.shuffle_button = QPushButton("🔀 隨機播放")
		self.shuffle_button.clicked.connect(self.toggle_shuffle)
		layout.addWidget(self.shuffle_button, 2, 1)  # 中間放置

		self.lyrics_button = QPushButton("📄 查詢歌詞")
		self.lyrics_button.clicked.connect(self.search_lyrics)
		layout.addWidget(self.lyrics_button, 2, 2)


		# 音量控制
		self.volume_label = QLabel("音量：70")
		layout.addWidget(self.volume_label, 3, 0)

		self.volume_slider = ClickableSlider(Qt.Horizontal)
		self.volume_slider.setRange(0, 100)
		self.volume_slider.setValue(70)
		self.player.audio_set_volume(70)
		self.volume_slider.valueChanged.connect(self.change_volume)
		layout.addWidget(self.volume_slider, 3, 1)

		self.mute_button = QPushButton("🔇 靜音")
		self.mute_button.setCheckable(True)
		self.mute_button.clicked.connect(self.toggle_mute)
		layout.addWidget(self.mute_button, 3, 2)


		# 時間控制
		self.time_label = QLabel("播放時間：00:00 / 00:00")
		layout.addWidget(self.time_label, 4, 0)

		self.position_slider = ClickableSlider(Qt.Horizontal)
		self.position_slider.setRange(0, 1000)
		self.position_slider.sliderMoved.connect(self.seek_position)
		layout.addWidget(self.position_slider, 4, 1, 1, 2)


		# 歌名顯示
		self.current_label = QLabel("正在播放：")
		self.current_title = MarqueeLabel(" ")
		layout.addWidget(self.current_label, 5, 0)
		layout.addWidget(self.current_title, 5, 1, 1, 2)

		# 歌曲總數顯示
		playlist_layout = QHBoxLayout()

		self.current_length = QLabel(f"歌曲數量：0 / 0")
		playlist_layout.addWidget(self.current_length)

		self.search_playlist = QPushButton("🔍 查詢歌單")
		self.search_playlist.clicked.connect(self.search_in_playlist)
		playlist_layout.addWidget(self.search_playlist)

		layout.addLayout(playlist_layout, 6, 0)  # 放在第六行，橫跨三欄
		

		self.export_playlist = QPushButton("📤 匯出歌單")
		self.export_playlist.clicked.connect(self.export_playlist_to_file)
		layout.addWidget(self.export_playlist, 6, 1)

		self.clear_button = QPushButton("⏏️ 清除歌單")
		self.clear_button.clicked.connect(self.clear_playlist)
		layout.addWidget(self.clear_button, 6, 2)

		# 新增預設設定按鈕
		default_settings_layout = QHBoxLayout()
		self.btn_set_def_playlist = QPushButton("📌 設為預設歌單")
		self.btn_set_def_playlist.clicked.connect(self.set_as_default_playlist)
		default_settings_layout.addWidget(self.btn_set_def_playlist)

		self.btn_set_def_vol = QPushButton("🔊 設為預設音量")
		self.btn_set_def_vol.clicked.connect(self.set_as_default_volume)
		default_settings_layout.addWidget(self.btn_set_def_vol)

		self.btn_open_settings = QPushButton("⚙️ 開啟設定介面")
		self.btn_open_settings.clicked.connect(self.open_settings_gui)
		default_settings_layout.addWidget(self.btn_open_settings)

		layout.addLayout(default_settings_layout, 7, 0, 1, 3)

		# 歌單顯示
		self.list_widget = QListWidget()
		self.list_widget.itemDoubleClicked.connect(lambda _: self.select_song())
		layout.addWidget(self.list_widget, 8, 0, 1, 3)  # 下移一列，原為 7

		self.setLayout(layout)


	def load_playlist(self):
		url = self.url_input.text()
		if not url:
			return
			
		# 啟動背景載入執行緒
		self.loader_thread = PlaylistLoader(url)
		self.loader_thread.finished.connect(self.on_playlist_loaded)
		self.loader_thread.start()

	def load_playlist_from_file(self, file_list):
		for file_path in file_list:
			if file_path.endswith('.m3u'):
				playlist = []
				with open(file_path, 'r', encoding='utf-8') as f:
					lines = [line.strip() for line in f if line.strip() and not line.startswith("#EXTM3U")]

				i = 0
				while i < len(lines):
					if lines[i].startswith("#EXTINF:"):
						title = lines[i].split(",", 1)[1] if "," in lines[i] else "未知標題"
						i += 1
						if i < len(lines):
							url = lines[i]
							playlist.append({'title': title, 'url': url})
					i += 1
			else:
				# 單純本地檔案
				title = os.path.basename(file_path)
				playlist = [{'title': title, 'url': file_path}]

			# 將讀到的這個檔案的歌曲加入播放清單並顯示
			for song in playlist:
				self.playlist.append(song)

		
		self.refresh_playlist_ui()  # 刷新 UI 顯示	
		self.update_playlist_status()  # 更新歌曲數量顯示


	def on_playlist_loaded(self, playlist, is_keyword):
		if is_keyword:
			dialog = SearchResultsDialog(playlist)  # search_results 是 [{'title':..., 'url':...}, ...]
			if dialog.exec_() == QDialog.Accepted:
				selected = dialog.get_selected_items()
				for item in selected:
					self.playlist.append(item)

		else:
			self.playlist.extend(playlist)
			
		self.refresh_playlist_ui()

	def clear_playlist(self):
		self.player.stop()  # 停止當前播放（如有）
		self.cleanup_temp_file()  # 清除暫存音訊（如果你有實作）

		self.playlist.clear()  # 清除內部播放清單
		self.list_widget.clear()  # 清空顯示列表
		self.current_index = 0
		self.current_title.setText(" ")
		self.update_playlist_status()  # 更新歌曲數量顯示

	def update_playlist_status(self):
		self.playlist_length = len(self.playlist)
		self.current_length.setText(f"歌曲數量：{self.current_index + 1 % self.playlist_length if self.playlist_length > 0 else 0} / {self.playlist_length}")

	def move_song_up(self, idx):
		if idx > 0:
			self.playlist[idx-1], self.playlist[idx] = self.playlist[idx], self.playlist[idx-1]
			self.refresh_playlist_ui(select_idx=idx-1)  # 移動後保持顯示

	def move_song_down(self, idx):
		if idx < len(self.playlist) - 1:
			self.playlist[idx+1], self.playlist[idx] = self.playlist[idx], self.playlist[idx+1]
			self.refresh_playlist_ui(select_idx=idx+1)

	def swap_songs(self, operator_idx, operation_idx):
		temp_song = self.playlist[operation_idx]
		self.playlist[operation_idx] = self.playlist[operator_idx]
		self.playlist[operator_idx] = temp_song

		self.refresh_playlist_ui()
	
	def delete_song(self, idx):
		self.playlist.pop(idx)
		self.refresh_playlist_ui()

	def more_options(self, idx):
		"""更多選項（如刪除、上移、下移）"""
		menu = QMenu(self)

		edit_action = QAction("📝 編輯")
		edit_action.triggered.connect(lambda: self.edit_select_song(idx))
		menu.addAction(edit_action)

		download_action = QAction("⬇️ 下載")
		download_action.triggered.connect(lambda: self.download_select_song(idx))
		menu.addAction(download_action)

		sshare_song_action = QAction("📄 歌詞")
		sshare_song_action.triggered.connect(lambda: self.search_lyrics(idx))
		menu.addAction(sshare_song_action)

		share_song_action = QAction("ℹ️ 分享")
		share_song_action.triggered.connect(lambda: self.copy_selected_song_url(idx))
		menu.addAction(share_song_action)

		menu.exec_(QCursor.pos())

	def refresh_playlist_ui(self, select_idx=None):
		"""清空並重新生成歌單 UI"""
		self.list_widget.clear()

		for i, song in enumerate(self.playlist):
			item = QListWidgetItem()
			widget = SongItemWidget(i, song['title'])

			# 綁定按鈕事件
			widget.btn_up.clicked.connect(lambda _, idx=i: self.move_song_up(idx))
			widget.btn_down.clicked.connect(lambda _, idx=i: self.move_song_down(idx))
			widget.btn_delete.clicked.connect(lambda _, idx=i: self.delete_song(idx))
			widget.btn_more.clicked.connect(lambda _, idx=i: self.more_options(idx))

			item.setSizeHint(widget.sizeHint())
			self.list_widget.addItem(item)
			self.list_widget.setItemWidget(item, widget)

		self.update_playlist_status()

		# ✅ 保持顯示指定歌曲
		if select_idx is not None and 0 <= select_idx < self.list_widget.count():
			self.list_widget.setCurrentRow(select_idx)
			item = self.list_widget.item(select_idx)
			self.list_widget.scrollToItem(item)   # <-- 自動捲到指定歌曲

	def edit_select_song(self, idx):
		EditSongsDialog(self, idx).exec_()

	def download_select_song(self, idx):
		url = self.playlist[idx]['url']
		title = self.playlist[idx]['title']

		if not url.startswith("http"):
			QMessageBox.warning(self, "無效的網址", "請選擇有效的 YouTube 網址或播放清單。")
			return

		# 先讓使用者選儲存路徑
		save_path, _ = QFileDialog.getOpenFileNames(
			self,
			"選擇儲存位置",
			f"{title}.mp3",
			"音訊檔案 (*.mp3)"
		)
		if not save_path:
			return  # 使用者取消

		# 啟動下載執行緒
		self.download_thread = DownloadThread(url, save_path)
		self.download_thread.download_finished.connect(self.on_download_finished)
		self.download_thread.start()


	def on_download_finished(self, success, message):
		if success:
			log.info("Main", f"下載完成：{message}")
			QMessageBox.information(self, "下載完成", f"音樂已儲存到：\n{message}")
		else:
			log.error("Main", f"下載失敗：{message}")
			QMessageBox.warning(self, "下載失敗", f"發生錯誤：\n{message}")


	def copy_selected_song_url(self, idx):
		song = self.playlist[idx]
		QApplication.clipboard().setText(f"透過 Youtube 音樂播放器分享這首歌給你：{song['title']}\n網址：{song['url']}")

		self.tray_icon.showMessage(
			"YouTube 音樂播放器",
			"已將該歌曲複製到剪貼簿！",
			QSystemTrayIcon.Information,
			3000
		)

	def play_music(self):
		if not self.playlist:
			return

		# 替換媒體期間忽略舊媒體可能延遲送達的 EndReached 事件
		self.is_handling_end = True
		self.player.stop()
		self.last_current = 0
		self.last_length = 0
		self.cleanup_temp_file()

		entry = self.playlist[self.current_index]
		log.info("Main", f"準備播放：{entry['title']} | {entry['url']}")
		self.current_title.setText(f"{entry['title']}")
		self.list_widget.setCurrentRow(self.current_index)
		self.temp_filepath = None

		# 啟動播放用的 QThread
		self.music_thread = MusicPlayerThread(entry)
		self.music_thread.play_success.connect(self.handle_play_success)
		self.music_thread.play_failed.connect(self.handle_play_failed)
		self.music_thread.start()

		self.update_playlist_status()  # 更新播放清單顯示

	def handle_media_end(self):
		if not self.playlist or self.is_handling_end:
			return

		self.is_handling_end = True
		if self.loop:
			self.play_music()
		else:
			self.play_next()

	def handle_play_success(self, media_path, is_downloaded=False, http_headers=None):
		# 串流（http）或本地檔案都可以用 media_new
		if not os.path.exists(media_path):
			if not media_path.startswith("http"):
				QMessageBox.critical(self, "錯誤", f"無法播放 {media_path}，\n請確認網址或檔案路徑是否正確。")
				self.is_handling_end = False
				return

		self.current_media = self.instance.media_new(media_path)

		# yt-dlp 擷取串流時取得的 HTTP 標頭，交給 VLC 使用。
		# VLC 的 HTTP access 支援 user-agent / referrer 這兩項選項。
		if media_path.startswith("http"):
			headers = http_headers or {}
			user_agent = headers.get("User-Agent") or headers.get("user-agent")
			referrer = headers.get("Referer") or headers.get("referer") or "https://www.youtube.com/"
			if user_agent:
				self.current_media.add_option(f":http-user-agent={user_agent}")
			if referrer:
				self.current_media.add_option(f":http-referrer={referrer}")

		self.player.set_media(self.current_media)
		self.player.play()
		self.watchdog.start(8000)
		log.info("Main", f"已交由 VLC 播放：{self.playlist[self.current_index]['title']}")
		self.is_handling_end = False
		
		# 如果是下載的檔案，記得保存 temp 檔路徑以便清理
		if not media_path.startswith("http") and is_downloaded:
			self.temp_filepath = media_path

	def handle_play_failed(self, msg):
		self.handle_playback_error(msg)

	def on_vlc_error(self):
		self.handle_playback_error("VLC 播放錯誤（可能是 HTTP 403）")

	def on_watchdog_timeout(self):
		state = self.player.get_state()
		if state not in (vlc.State.Playing, vlc.State.Paused):
			self.handle_playback_error(f"逾時未開始播放（VLC 狀態：{state}）")

	def handle_playback_error(self, reason):
		if not self.playlist or self.is_handling_error:
			return
		self.is_handling_error = True
		self.watchdog.stop()

		entry = self.playlist[self.current_index]

		if self.retry_count < self.max_retries:
			self.retry_count += 1
			log.error("Main", f"播放失敗（{reason}），第 {self.retry_count}/{self.max_retries} 次重試：{entry['title']}")
			QTimer.singleShot(1000, self._retry_play)
			return

		log.error("Main", f"重試 {self.max_retries} 次仍失敗，跳過：{entry['title']} | {entry['url']} | 原因：{reason}")
		self.retry_count = 0
		self.consecutive_skips += 1
		self.is_handling_error = False

		if self.consecutive_skips >= len(self.playlist):
			log.error("Main", "整份歌單連續播放失敗，已停止自動跳歌")
			self.consecutive_skips = 0
			self.tray_icon.showMessage("YouTube 音樂播放器", "連續多首播放失敗，已停止。", QSystemTrayIcon.Warning, 5000)
			return

		QTimer.singleShot(500, self.play_next)

	def _retry_play(self):
		self.is_handling_error = False
		self.play_music()



	def cleanup_temp_file(self):
		if self.temp_filepath and os.path.exists(self.temp_filepath):
			try:
				os.remove(self.temp_filepath)
				print(f"已刪除暫存檔：{self.temp_filepath}")
			except Exception as e:
				print(f"刪除檔案失敗：{e}")
		self.temp_filepath = None


	def toggle_pause(self):
		if self.player.is_playing():
			self.player.pause()
			self.tray_icon.update_playing_state(False)  # 暫停時
			self.pause_button.setText("⏯️ 繼續")
		else:
			self.player.play()
			self.tray_icon.update_playing_state(True)   # 開始播放時
			self.pause_button.setText("⏯️ 暫停")


	def play_next(self):
		if not self.playlist:
			return

		self.retry_count = 0
		self.current_index = (self.current_index + 1) % len(self.playlist)
		self.play_music()

	def play_prev(self):
		if not self.playlist:
			return

		self.retry_count = 0
		self.current_index = (self.current_index - 1 + len(self.playlist)) % len(self.playlist)
		self.play_music()

	

	def toggle_loop(self):
		self.loop = not self.loop
		status = "🟢" if self.loop else "🟥"
		self.loop_button.setText(f"🔁 循環播放：{status}")
		self.tray_icon.loop_action.setText(f"🔁 循環播放：{status}")

	def toggle_shuffle(self):
		random.shuffle(self.playlist)
		self.refresh_playlist_ui()

	

	def open_gemini_settings(self):
		"""隨時呼叫這個函式，就可以打開設定視窗讓用戶換模型"""
		dialog = GeminiSettingsDialog(self)
		dialog.exec_()

	def get_gemini_config(self):
		"""讀取目前的設定"""
		if os.path.exists(CONFIG_FILE):
			try:
				with open(CONFIG_FILE, "r", encoding="utf-8") as f:
					return json.load(f)
			except:
				pass
		return {}

	def load_api_key(self):
		"""讀取設定檔中的 API Key"""
		if os.path.exists(CONFIG_FILE):
			try:
				with open(CONFIG_FILE, "r", encoding="utf-8") as f:
					config = json.load(f)
					return config.get("gemini_api_key", "")
			except Exception as e:
				print("讀取設定檔失敗:", e)
		return ""

	def save_api_key(self, api_key):
		"""將 API Key 存入設定檔"""
		self.update_config("gemini_api_key", api_key)

	def update_config(self, key, value):
		"""通用的設定更新函式"""
		config = self.get_gemini_config()
		config[key] = value
		try:
			with open(CONFIG_FILE, "w", encoding="utf-8") as f:
				json.dump(config, f, indent=4)
		except Exception as e:
			print(f"儲存設定失敗: {e}")

	def set_as_default_playlist(self):
		"""將目前的播放清單儲存為預設歌單 (m3u)"""
		if not self.playlist:
			QMessageBox.warning(self, "失敗", "播放清單是空的，無法設為預設。")
			return

		# 修正：使用絕對路徑確保儲存成功
		default_m3u = os.path.join(SCRIPT_DIR, "default_playlist.m3u")
		try:
			with open(default_m3u, "w", encoding="utf-8") as f:
				f.write("#EXTM3U\n")
				for item in self.playlist:
					f.write(f"#EXTINF:-1,{item['title']}\n")
					f.write(f"{item['url']}\n")
			
			self.update_config("default_playlist_path", default_m3u)
			QMessageBox.information(self, "成功", f"已將當前歌單儲存並設為預設啟動歌單。\n檔案位置：{default_m3u}")
		except Exception as e:
			QMessageBox.critical(self, "錯誤", f"無法儲存預設歌單至 {default_m3u}：\n{e}")

	def set_as_default_volume(self):
		"""將目前的音量設為預設音量"""
		current_vol = self.volume_slider.value()
		self.update_config("default_volume", current_vol)
		QMessageBox.information(self, "成功", f"已將預設音量設為 {current_vol}%。")

	def open_settings_gui(self):
		SettingsDialog(self).exec_()

	def load_default_settings(self):
		"""啟動時載入預設設定"""
		config = self.get_gemini_config()
		
		# 1. 載入預設音量
		def_vol = config.get("default_volume", 70)
		self.volume_slider.setValue(def_vol)
		self.change_volume(def_vol)

		# 2. 詢問是否載入預設歌單
		playlist_path = config.get("default_playlist_path", "")
		if playlist_path and os.path.exists(playlist_path):
			reply = QMessageBox.question(
				self, '啟動提示', '偵測到預設歌單，是否要自動載入？',
				QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes
			)
			if reply == QMessageBox.Yes:
				self.load_playlist_from_file([playlist_path])

		self.max_retries = config.get("max_retries", 2)

	def search_lyrics(self, selected_index=None, custom_query=None):
		if isinstance(selected_index, bool):
			selected_index = None
			# 讀取設定檔
		config = self.get_gemini_config()
		api_key = config.get("gemini_api_key", "")
		model_name = config.get("gemini_model", "")

		# 防呆
		if not api_key or not model_name:
			self.tray_icon.showMessage("提示", "請先設定 Gemini API 與模型", 1, 3000)
			self.open_gemini_settings()
			return

		if not self.playlist:
			return

		selected_index = self.current_index if selected_index is None else selected_index
		
		# 🌟 取得完整的影片標題與網址
		self.current_lyrics_title = self.playlist[selected_index]["title"]
		self.current_lyrics_url = self.playlist[selected_index]["url"]
		current_url = self.playlist[selected_index]["url"]

		# 🌟 顯示載入中彈出視窗
		msg = "正在搜尋歌詞..." if not custom_query else f"正在搜尋：{custom_query}"
		self.loading_dialog = QProgressDialog(msg, None, 0, 0, self)
		self.loading_dialog.setWindowTitle("請稍候")
		self.loading_dialog.setWindowModality(Qt.NonModal)
		self.loading_dialog.setCancelButton(None) 
		self.loading_dialog.show()

		# 🌟 啟動 Worker (傳遞新參數：custom_query, skip_cache)
		# 如果有自定義查詢，通常代表使用者想修正結果，因此強制跳過快取
		skip_cache = True if custom_query else False
		self.lyrics_worker = GeminiLyricsWorker(
			self.current_lyrics_title, current_url, api_key, model_name, 
			custom_query=custom_query, skip_cache=skip_cache
		)
		self.lyrics_worker.signal_done.connect(self.on_lyrics_found)
		self.lyrics_worker.signal_need_reset.connect(self.handle_gemini_error) 
		self.lyrics_worker.start()

	def on_lyrics_found(self, lyrics):
		# 關閉載入中視窗
		if hasattr(self, 'loading_dialog'):
			self.loading_dialog.close()
			
		if lyrics:
			# 🌟 傳遞更多資訊給 LyricsDialog
			current_url = getattr(self, "current_lyrics_url", "")
			self.lyrics_window = LyricsDialog(self.current_lyrics_title, current_url, lyrics, self)
			self.lyrics_window.setWindowModality(Qt.NonModal) 
			self.lyrics_window.show()
		else:
			QMessageBox.information(self, "搜不到", "抱歉，找不到這首歌的完整歌詞。\n您可以點擊「重新搜尋」並手動輸入關鍵字。")
			# 即使沒找到，也開啟一個空的對話框讓使用者可以「重新搜尋」
			self.lyrics_window = LyricsDialog(self.current_lyrics_title, "", "", self)
			self.lyrics_window.show()

	def handle_gemini_error(self, error_type):
		"""當模型失效或額度爆掉時觸發"""
		if error_type == "quota":
			msg = "您的 API 免費額度似乎已經用盡了！\n請更換一個 Google 帳號申請新的 API Key。"
		elif error_type == "invalid_model":
			msg = "您目前選擇的 AI 模型已失效或被移除！\n請重新驗證並選擇其他模型。"
		else:
			msg = "發生未知錯誤，請檢查網路或 API 狀態。"
			
		QMessageBox.critical(self, "Gemini API 異常", msg)
		# 強制開啟設定視窗讓用戶重選
		self.open_gemini_settings()

	def search_in_playlist(self):
		dialog = PlaylistSearchDialog(self.playlist, self)
		if dialog.exec_() == QDialog.Accepted:
			idx = dialog.get_selected_index()
			if idx is not None:
				self.select_song(idx)  # 你自己的「播放第 i 首歌」的方法

	def export_playlist_to_file(self):
		if not self.playlist:
			QMessageBox.warning(self, "沒有歌曲", "播放清單是空的，無法匯出。")
			return

		ExportPlaylistDialog(self.playlist, self)

	def browse_local_file(self):
		file_path, _ = QFileDialog.getOpenFileNames(
			self,
			"選擇音樂或播放清單檔案",
			"",
			"所有支援檔案 (*.mp3 *.wav *.m4a *.flac *.ogg *.m3u *.txt);;"
			"音訊檔案 (*.mp3 *.wav *.m4a *.flac *.ogg);;"
			"播放清單 (*.m3u *.txt)"
		)
		if file_path:
			self.load_playlist_from_file(file_path)

	def change_volume(self, value):
		self.player.audio_set_volume(value)
		self.volume_label.setText(f"音量：{value}")

	def toggle_mute(self):
		muted = self.player.audio_get_mute()
		self.mute_button.setText("🔊 取消靜音" if not muted else "🔇 靜音")
		self.tray_icon.update_mute_state(not muted)
		self.player.audio_toggle_mute()


	def select_song(self, idx=None):
		row = self.list_widget.currentRow() if idx is None else idx
		
		if row != -1:
			self.retry_count = 0
			self.current_index = row
			self.pause_button.setText("⏯️ 暫停")
			self.play_music()
			self.update_playlist_status()  # 更新歌曲數量顯示

	def seek_position(self, position):
		if self.player.get_length() > 0:
			new_time = int(position / 1000 * self.player.get_length())
			self.seeking = True
			self.player.set_time(new_time)
			QTimer.singleShot(500, lambda: setattr(self, 'seeking', False))

	def update_status(self, current, length, state):
		if not self.playlist:
			return 

		if state == vlc.State.Playing:
			self.watchdog.stop()
			self.retry_count = 0
			self.consecutive_skips = 0
			self.last_current, self.last_length = current, length
		
		entry = self.playlist[self.current_index]
		title = entry['title']

		if not self.seeking:
			# 這裡也不用 self.player.get_time() 了，直接用傳進來的 current, length
			if length > 0:
				ratio = current / length
				self.position_slider.setValue(int(ratio * 1000))

			total_time = f"{length // 60000:02}:{(length // 1000) % 60:02}" if length > 0 else "00:00"
			
			# 防止剛開始 current 為 -1
			safe_current = current if current >= 0 else 0
			current_time = f"{safe_current // 60000:02}:{(safe_current // 1000) % 60:02}"
			
			self.time_label.setText(f"播放時間：{current_time} / {total_time}")
			self.tray_icon.update_status(title, current_time, total_time)



	def closeEvent(self, event):
		reply = QMessageBox.question(
			self,
			"關閉程式確認",
			"您確定要關閉程式嗎？",
			QMessageBox.Yes | QMessageBox.No,
			QMessageBox.Yes
		)

		if reply == QMessageBox.No:
			event.ignore()  # 忽略關閉，隱藏視窗
			self.hide()
			self.tray_icon.showMessage(
				"YouTube 音樂播放器",
				"程式已隱藏至通知列。",
				QSystemTrayIcon.Information,
				3000
			)
		else:
			self.quit_app()


	def on_tray_icon_activated(self, reason):
			"""點擊托盤圖示的回調"""
			if reason == QSystemTrayIcon.DoubleClick:
				self.showNormal()
				self.activateWindow()  # 將視窗帶到前景

	def quit_app(self):
			"""結束程式，清理資源"""
			log.info("Main", "播放器正在關閉")
			self.tray_icon.hide()
			self.status_worker.stop()
			QApplication.quit()


if __name__ == "__main__":
	app = QApplication(sys.argv)
	window = YouTubePlayer()
	window.show()
	sys.exit(app.exec_())
