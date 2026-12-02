import time

from yt_dlp import YoutubeDL
from PyQt5.QtCore import QThread, pyqtSignal

class MusicPlayerThread(QThread):
	play_success = pyqtSignal(str, bool)  # 成功串流或下載後回傳媒體路徑（串流為 URL，下載為本地檔案）
	play_failed = pyqtSignal(str)   # 播放錯誤訊息

	def __init__(self, entry, parent=None):
		super().__init__(parent)
		self.entry = entry
		self.temp_filepath = None
		
	def run(self):
		ydl_opts = {
			'format': 'bestaudio[ext=m4a]/bestaudio/best',  # 優先 m4a
			'noplaylist': True,
			'quiet': True,
			
			# 🌟 加入這行：微調 YouTube 擷取器的客戶端設定，能繞過部分嚴格驗證
			# 'extractor_args': {'youtube': {'player_client': ['android', 'web']}}
		}

		if not self.entry['url'].startswith("https://"):
			self.play_success.emit(self.entry['url'], False)

		else:
			try:
				with YoutubeDL(ydl_opts) as ydl:
					info = ydl.extract_info(self.entry['url'], download=False)
					stream_url = info['url']
					self.play_success.emit(stream_url, False)
					return
			except Exception as e:
				self.play_failed.emit(f"播放失敗：{e}")
				print("串流失敗，改為下載音訊播放")

			# try:
			# 	with YoutubeDL(ydl_opts) as ydl:
			# 		info = ydl.extract_info(self.entry['url'], download=True)
			# 		time.sleep(1)
			# 		self.temp_filepath = os.path.join(temp_dir, ydl.prepare_filename(info))
			# 		self.play_success.emit(os.path.abspath(self.temp_filepath), True)
			# except Exception as e:
			# 	self.play_failed.emit(f"播放失敗：{e}")

class DownloadThread(QThread):
	download_finished = pyqtSignal(bool, str)

	def __init__(self, url, save_path, parent=None):
		super().__init__(parent)
		self.url = url
		self.save_path = save_path

	def run(self):
		try:
			ydl_opts = {
				'format': 'bestaudio/best',
				'outtmpl': self.save_path,
				'postprocessors': [{
					'key': 'FFmpegExtractAudio',
					'preferredcodec': 'mp3',
					'preferredquality': '192',
				}],
				'quiet': True,
			}
			with YoutubeDL(ydl_opts) as ydl:
				ydl.download([self.url])
			self.download_finished.emit(True, self.save_path)
		except Exception as e:
			self.download_finished.emit(False, str(e))

class VlcStatusWorker(QThread):
	# 定義信號：分別傳送 (當前時間, 總長度, 狀態)
	# 使用 int, int, object (因為 state 是 vlc 的物件)
	status_updated = pyqtSignal(int, int, object)

	def __init__(self, player):
		super().__init__()
		self.player = player
		self.is_running = True

	def run(self):
		while self.is_running:
			if self.player:
				try:
					# 這些是有可能卡住的網路操作，現在在背景跑
					current = self.player.get_time()
					length = self.player.get_length()
					state = self.player.get_state()
					
					# 發射信號回主線程 (這不會卡住)
					self.status_updated.emit(current, length, state)
				except Exception as e:
					print(f"VLC Worker Error: {e}")
			
			# 不需要太快，0.2 ~ 0.5 秒一次即可
			time.sleep(0.2)

	def stop(self):
		self.is_running = False
		self.wait()