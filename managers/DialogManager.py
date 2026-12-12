import os
import json

from PyQt5.QtWidgets import QPushButton, QLineEdit, QListWidget, QLabel, QHBoxLayout, QMessageBox, QDialog, QVBoxLayout, QListWidgetItem, QFileDialog, QTextBrowser, QTextEdit, QFormLayout, QSpinBox
from PyQt5.QtCore import Qt, QThread, pyqtSignal

from google import genai
from managers.DataManager import CONFIG_FILE
from managers.LogManager import log

class SearchResultsDialog(QDialog):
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
		
	def __init__(self, results, parent=None):
		super().__init__(parent)
		self.setWindowTitle("搜尋結果")
		self.resize(400, 300)
		self.apply_custom_theme()

		layout = QVBoxLayout(self)
		self.list_widget = QListWidget()
		self.list_widget.setSelectionMode(QListWidget.SingleSelection)

		# 限制只顯示前五個
		for i, item in enumerate(results):
			list_item = QListWidgetItem(f"{i + 1}. {item['title']}")
			list_item.setData(Qt.UserRole, item['url'])
			self.list_widget.addItem(list_item)

		layout.addWidget(self.list_widget)

		# 確定與取消按鈕
		button_layout = QHBoxLayout()
		btn_ok = QPushButton("加入播放清單")
		btn_cancel = QPushButton("取消")
		btn_ok.clicked.connect(self.accept)
		btn_cancel.clicked.connect(self.reject)
		button_layout.addWidget(btn_ok)
		button_layout.addWidget(btn_cancel)
		layout.addLayout(button_layout)

	def get_selected_items(self):
		"""回傳使用者選取的項目（格式：{'title':..., 'url':...}）"""
		selected = []
		for item in self.list_widget.selectedItems():
			selected.append({
				'title': item.text(),
				'url': item.data(Qt.UserRole)
			})
		return selected

class EditSongsDialog(QDialog):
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
		QLineEdit {
			background-color: #2a2a3a;
			border: 1px solid #555;
			border-radius: 4px;
			padding: 4px;
		}
		""")

	def __init__(self, idx, parent=None):
		super().__init__(parent)
		self.setWindowTitle("編輯歌曲")
		self.resize(400, 180)
		self.apply_custom_theme()

		self.player = parent
		self.idx = idx
		self.now_song = parent.playlist[idx] if parent else {"title": "", "url": ""}

		layout = QVBoxLayout(self)

		# 標題輸入
		hl_title = QHBoxLayout()
		hl_title.addWidget(QLabel("標題："))
		self.title_edit = QLineEdit(self.now_song.get("title", ""))
		hl_title.addWidget(self.title_edit)
		layout.addLayout(hl_title)

		# 網址輸入 + 瀏覽
		hl_url = QHBoxLayout()
		hl_url.addWidget(QLabel("網址/路徑："))
		self.url_edit = QLineEdit(self.now_song.get("url", ""))
		btn_browse = QPushButton("瀏覽")
		btn_browse.clicked.connect(self.browse_file)
		hl_url.addWidget(self.url_edit)
		hl_url.addWidget(btn_browse)
		layout.addLayout(hl_url)

		# 按鈕區
		hl_buttons = QHBoxLayout()
		btn_save = QPushButton("儲存")
		btn_cancel = QPushButton("取消")
		btn_preview = QPushButton("預覽")
		hl_buttons.addWidget(btn_save)
		hl_buttons.addWidget(btn_cancel)
		hl_buttons.addWidget(btn_preview)
		layout.addLayout(hl_buttons)

		btn_save.clicked.connect(self.save_changes)
		btn_cancel.clicked.connect(self.reject)
		btn_preview.clicked.connect(self.preview)

	def browse_file(self):
		file_path, _ = QFileDialog.getOpenFileName(
			self, "選擇音樂檔案", "",
			"音訊檔案 (*.mp3 *.wav *.m4a *.flac *.ogg *.m3u *.txt);;所有檔案 (*)"
		)
		if file_path:
			self.url_edit.setText(file_path)

	def save_changes(self):
		new_title = self.title_edit.text().strip()
		new_url = self.url_edit.text().strip()
		if self.player:
			self.player.playlist[self.idx]["title"] = new_title
			self.player.playlist[self.idx]["url"] = new_url
			# 更新顯示
			self.player.list_widget.item(self.idx).setText(new_title)
		self.accept()

	def preview(self):
		url = self.url_edit.text().strip()
		if not url:
			return
		if os.path.exists(url):
			os.startfile(url)
		else:
			webbrowser.open(url)

class PlaylistLoader(QThread):
	finished = pyqtSignal(list, bool)

	def __init__(self, url, parent=None):
		super().__init__(parent)
		self.url = url
		self.is_keyword = False

	def normalize_url(self, url):
		try:
			query = parse_qs(urlparse(url).query)
			if "list" in query:
				return f"https://www.youtube.com/playlist?list={query['list'][0]}"
		except:
			pass
		return url

	def run(self):
		playlist = []

		ydl_opts = {
			'extract_flat': True,
			'skip_download': True,
			'quiet': True,
			'ignoreerrors': True,
			'noplaylist': False
		}

		with YoutubeDL(ydl_opts) as ydl:
			try:
				if self.url.startswith("https://"):
					self.url = self.normalize_url(self.url)
					print(self.url)
					info = ydl.extract_info(self.url, download=False)
					
					print(info.keys())
					print(info.get('title'))
					print(info.get('entries'))
				else:
					self.is_keyword = True
					info = ydl.extract_info(
						f"ytsearch5:{self.url}",
						download=False
					)

				entries = info.get('entries', [info])

				for entry in entries:
					if not entry:
						continue

					video_id = entry.get('id')
					video_url = (
						f"https://www.youtube.com/watch?v={video_id}"
						if video_id else entry.get('url')
					)

					if not video_url:
						continue

					playlist.append({
						'title': entry.get('title', video_url),
						'url': video_url
					})

			except Exception as e:
				print(f"讀取失敗：{e}")

		self.finished.emit(playlist, self.is_keyword)

class PlaylistSearchDialog(QDialog):
	def __init__(self, playlist, parent=None):
		super().__init__(parent)
		self.setWindowTitle("搜尋歌單")
		self.resize(400, 300)

		self.playlist = playlist

		layout = QVBoxLayout(self)
		self.search_input = QLineEdit()
		self.search_input.setPlaceholderText("輸入關鍵字…")
		layout.addWidget(self.search_input)

		self.list_widget = QListWidget()
		layout.addWidget(self.list_widget)

		btn_close = QPushButton("關閉")
		btn_close.clicked.connect(self.close)
		layout.addWidget(btn_close)

		self.search_input.textChanged.connect(self.update_results)
		self.list_widget.itemDoubleClicked.connect(self.select_item)

	def update_results(self, keyword):
		self.list_widget.clear()
		keyword = keyword.lower()
		for idx, song in enumerate(self.playlist):
			if keyword in song['title'].lower():
				item = QListWidgetItem(f"{idx+1}. {song['title']}")
				item.setData(1, idx)  # 存下 index
				self.list_widget.addItem(item)

	def select_item(self, item):
		idx = item.data(1)
		self.accept()
		self.selected_index = idx

	def get_selected_index(self):
		return getattr(self, 'selected_index', None)

class ExportPlaylistDialog(QDialog):
	def __init__(self, playlist, parent=None):
		super().__init__(parent)
		self.playlist = playlist
		self.save_playlist()
	
	def save_playlist(self):
		# 出現「另存為」對話框
		path, _ = QFileDialog.getSaveFileName(
			self,
			"匯出播放清單",
			"playlist.m3u",
			"M3U 檔案 (*.m3u)"
		)
	
		if not path:
			return  # 使用者取消
	
		# 確保副檔名
		if not path.lower().endswith(".m3u"):
			path = os.path.join(path, "m3u")
	
		try:
			with open(path, "w", encoding="utf-8") as f:
				f.write("#EXTM3U\n")
				
			for item in self.playlist:
				f.write(f"#EXTINF:-1,{item['title']}\n")
				f.write(f"{item['url']}\n")
	
			QMessageBox.information(self, "匯出成功", f"播放清單已儲存到：\n{path}")
		except Exception as e:
			QMessageBox.critical(self, "匯出失敗", f"無法儲存播放清單：\n{e}")
				
class GeminiSettingsDialog(QDialog):
	def __init__(self, parent=None):
		super().__init__(parent)
		self.setWindowTitle("Gemini 歌詞設定與教學")
		self.resize(500, 300) # 因為選項變少了，高度縮小一點
		self.setup_ui()
		self.load_current_config()

	def setup_ui(self):
		layout = QVBoxLayout(self)

		# --- 步驟一：教學區塊 ---
		tutorial_text = """
		<h3>步驟一：取得免費的 API Key</h3>
		<ol>
			<li>點擊前往 <a href="https://aistudio.google.com/app/apikey">Google AI Studio</a></li>
			<li>登入您的 Google 帳號</li>
			<li>點擊左上角的 <b>「Create API key」</b></li>
			<li>將產生的一長串英文數字複製下來</li>
		</ol>
		"""
		self.browser = QTextBrowser()
		self.browser.setOpenExternalLinks(True) 
		self.browser.setHtml(tutorial_text)
		self.browser.setMaximumHeight(150)
		layout.addWidget(self.browser)

		# --- 步驟二：輸入 API Key ---
		layout.addWidget(QLabel("<b>步驟二：貼上您的 API Key</b>"))
		self.key_input = QLineEdit()
		self.key_input.setPlaceholderText("請在此貼上 API Key (例如：AIzaSy...)")
		self.key_input.setEchoMode(QLineEdit.PasswordEchoOnEdit) 
		layout.addWidget(self.key_input)

		# 🌟 合併按鈕：驗證並自動儲存
		self.btn_verify_save = QPushButton("驗證 API Key 並自動設定最佳模型")
		self.btn_verify_save.clicked.connect(self.verify_and_save)
		layout.addWidget(self.btn_verify_save)

	def load_current_config(self):
		if os.path.exists(CONFIG_FILE):
			try:
				with open(CONFIG_FILE, "r", encoding="utf-8") as f:
					config = json.load(f)
					saved_key = config.get("gemini_api_key", "")
					if saved_key:
						self.key_input.setText(saved_key)
			except:
				pass

	def verify_and_save(self):
		api_key = self.key_input.text().strip()
		if not api_key:
			QMessageBox.warning(self, "錯誤", "請先輸入 API Key！")
			return

		self.btn_verify_save.setText("驗證中，尋找最佳模型...")
		self.btn_verify_save.setEnabled(False)
		
		try:
			client = genai.Client(api_key=api_key)
			available_models = []
			
			for m in client.models.list():
				supported = getattr(m, 'supported_generation_methods', [])
				if supported is None:
					supported = []
				if 'generateContent' in supported or 'gemini' in m.name.lower():
					available_models.append(m.name.replace("models/", ""))
			
			if not available_models:
				raise Exception("此 API Key 無法存取任何生成模型。")

			# 🌟 自動決策邏輯：優先找檔名有 flash 的最新模型
			flash_models = [name for name in available_models if 'flash' in name.lower()]
			best_model = flash_models[0] if flash_models else available_models[0]

			# 寫入設定檔
			config = {"gemini_api_key": api_key, "gemini_model": best_model}
			with open(CONFIG_FILE, "w", encoding="utf-8") as f:
				json.dump(config, f, indent=4)
				
			QMessageBox.information(self, "成功", f"設定完成！\n已為您自動綁定最佳模型：{best_model}")
			self.accept()
			
		except Exception as e:
			QMessageBox.critical(self, "驗證失敗", f"API Key 無效或網路錯誤：\n{e}")
		finally:
			self.btn_verify_save.setText("驗證 API Key 並自動設定最佳模型")
			self.btn_verify_save.setEnabled(True)

class LyricsDialog(QDialog):
	def __init__(self, raw_title, url, lyrics, parent=None):
		super().__init__(parent)
		self.raw_title = raw_title
		self.url = url
		self.player_player = parent
		self.setWindowTitle(f"歌詞 - {raw_title}")
		self.resize(500, 750)

		# 🌟 套用深色主題與強制字體大小
		self.setStyleSheet("""
			QDialog {
				background-color: #1e1e2f;
				color: #ffffff;
			}
			QPushButton {
				background-color: #2e2e3f;
				color: white;
				border: 1px solid #555;
				border-radius: 6px;
				padding: 8px;
				font-size: 14px;
			}
			QPushButton:hover { background-color: #3e3e5f; }
			QTextEdit {
				background-color: #2a2a3a;
				color: #ffffff;
				border: 1px solid #555;
				border-radius: 4px;
				font-size: 22px; /* 這裡直接設定像素大小，確保視覺上明顯變大 */
				line-height: 1.6;
			}
		""")

		layout = QVBoxLayout(self)
		
		# 頂部控制列
		ctrl_layout = QHBoxLayout()
		self.btn_edit = QPushButton("📝 編輯歌詞")
		self.btn_save = QPushButton("💾 儲存變更")
		self.btn_save.setEnabled(False)
		self.btn_research = QPushButton("🔍 重新搜尋")
		
		ctrl_layout.addWidget(self.btn_edit)
		ctrl_layout.addWidget(self.btn_save)
		ctrl_layout.addWidget(self.btn_research)
		layout.addLayout(ctrl_layout)

		# 歌詞顯示區
		self.text_edit = QTextEdit()
		self.text_edit.setReadOnly(True)
		self.text_edit.setPlainText(lyrics)
		layout.addWidget(self.text_edit)

		# 事件連接
		self.btn_edit.clicked.connect(self.toggle_edit)
		self.btn_save.clicked.connect(self.save_lyrics)
		self.btn_research.clicked.connect(self.manual_research)

	def toggle_edit(self):
		is_readonly = self.text_edit.isReadOnly()
		self.text_edit.setReadOnly(not is_readonly)
		self.btn_save.setEnabled(is_readonly)
		self.btn_edit.setText("🔓 鎖定" if is_readonly else "📝 編輯歌詞")

	def save_lyrics(self):
		new_lyrics = self.text_edit.toPlainText()
		# 這裡需要一個能產生 song_key 的方法，簡單起見，我們只存 raw_title 的關聯
		lyric_db.save_lyrics(self.raw_title, self.raw_title.lower(), new_lyrics)
		QMessageBox.information(self, "成功", "歌詞已手動更新至資料庫。")
		self.btn_save.setEnabled(False)
		self.text_edit.setReadOnly(True)
		self.btn_edit.setText("📝 編輯歌詞")

	def manual_research(self):
		from PyQt5.QtWidgets import QInputDialog
		query, ok = QInputDialog.getText(self, "手動搜尋", "請輸入歌手與歌名關鍵字：", QLineEdit.Normal, self.raw_title)
		if ok and query:
			if self.player_player:
				self.close()
				self.player_player.search_lyrics(custom_query=query)


class SettingsDialog(QDialog):
	def __init__(self, parent):
		super().__init__(parent)
		self.player = parent
		self.setWindowTitle("設定")
		self.resize(380, 240)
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
		QPushButton:hover { background-color: #3e3e5f; }
		QPushButton:pressed { background-color: #5e5e7f; }
		QSpinBox {
			background-color: #2a2a3a;
			border: 1px solid #555;
			border-radius: 4px;
			padding: 4px;
		}
		""")

		config = parent.get_gemini_config()
		layout = QVBoxLayout(self)

		form = QFormLayout()

		# 自動重試次數
		self.retry_spin = QSpinBox()
		self.retry_spin.setRange(0, 10)
		self.retry_spin.setValue(config.get("max_retries", parent.max_retries))
		self.retry_spin.setToolTip("0 = 不重試，失敗直接跳過")
		form.addRow("失敗自動重試次數：", self.retry_spin)

		# 預設音量
		self.volume_spin = QSpinBox()
		self.volume_spin.setRange(0, 100)
		self.volume_spin.setSuffix(" %")
		self.volume_spin.setValue(config.get("default_volume", 70))
		btn_current_vol = QPushButton("用目前音量")
		btn_current_vol.clicked.connect(
			lambda: self.volume_spin.setValue(self.player.volume_slider.value())
		)
		vol_row = QHBoxLayout()
		vol_row.addWidget(self.volume_spin)
		vol_row.addWidget(btn_current_vol)
		form.addRow("預設音量：", vol_row)

		layout.addLayout(form)

		# 直接呼叫主視窗原本的功能
		btn_playlist = QPushButton("📌 將目前歌單設為預設歌單")
		btn_playlist.clicked.connect(self.player.set_as_default_playlist)
		layout.addWidget(btn_playlist)

		btn_gemini = QPushButton("🤖 Gemini API 設定")
		btn_gemini.clicked.connect(self.player.open_gemini_settings)
		layout.addWidget(btn_gemini)

		layout.addStretch()

		# 儲存 / 取消
		btn_row = QHBoxLayout()
		btn_save = QPushButton("儲存")
		btn_cancel = QPushButton("取消")
		btn_save.clicked.connect(self.save_settings)
		btn_cancel.clicked.connect(self.reject)
		btn_row.addWidget(btn_save)
		btn_row.addWidget(btn_cancel)
		layout.addLayout(btn_row)

	def save_settings(self):
		retries = self.retry_spin.value()
		volume = self.volume_spin.value()

		self.player.update_config("max_retries", retries)
		self.player.update_config("default_volume", volume)
		self.player.max_retries = retries   # 立即生效，不用重啟

		log.info("Settings", f"設定已儲存：重試 {retries} 次、預設音量 {volume}")
		self.accept()