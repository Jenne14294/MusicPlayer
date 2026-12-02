import os
import sqlite3
import requests

from google import genai
from PyQt5.QtCore import QThread, pyqtSignal
from yt_dlp import YoutubeDL

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(SCRIPT_DIR, "config.json")
DB_FILE = os.path.join(SCRIPT_DIR, "music_player.db")


class LyricDatabase:
	def __init__(self, db_path):
		self.db_path = db_path
		self._init_db()

	def _init_db(self):
		conn = sqlite3.connect(self.db_path)
		cursor = conn.cursor()
		cursor.execute('''
			CREATE TABLE IF NOT EXISTS lyrics_cache (
				id INTEGER PRIMARY KEY AUTOINCREMENT,
				raw_title TEXT UNIQUE,
				song_key TEXT,
				lyrics TEXT,
				timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
			)
		''')
		cursor.execute('CREATE INDEX IF NOT EXISTS idx_song_key ON lyrics_cache (song_key)')
		conn.commit()
		conn.close()

	def get_lyrics_by_raw_title(self, raw_title):
		try:
			conn = sqlite3.connect(self.db_path)
			cursor = conn.cursor()
			cursor.execute('SELECT lyrics FROM lyrics_cache WHERE raw_title = ?', (raw_title,))
			result = cursor.fetchone()
			conn.close()
			return result[0] if result else None
		except Exception as e:
			print(f"資料庫讀取失敗 (raw_title): {e}")
			return None

	def get_lyrics_by_song_key(self, song_key):
		try:
			conn = sqlite3.connect(self.db_path)
			cursor = conn.cursor()
			cursor.execute('SELECT lyrics FROM lyrics_cache WHERE song_key = ? LIMIT 1', (song_key,))
			result = cursor.fetchone()
			conn.close()
			return result[0] if result else None
		except Exception as e:
			print(f"資料庫讀取失敗 (song_key): {e}")
			return None

	def save_lyrics(self, raw_title, song_key, lyrics):
		try:
			conn = sqlite3.connect(self.db_path)
			cursor = conn.cursor()
			cursor.execute('''
				INSERT OR REPLACE INTO lyrics_cache (raw_title, song_key, lyrics)
				VALUES (?, ?, ?)
			''', (raw_title, song_key, lyrics))
			conn.commit()
			conn.close()
		except Exception as e:
			print(f"資料庫寫入失敗: {e}")

# --- 修改後的 Worker 部分 ---
class GeminiLyricsWorker(QThread):
	signal_done = pyqtSignal(str)
	signal_need_reset = pyqtSignal(str) 

	def __init__(self, raw_title, url, api_key, model_name, custom_query=None, skip_cache=False):
		super().__init__()
		self.raw_title = raw_title
		self.url = url
		self.api_key = api_key
		self.model_name = model_name
		self.custom_query = custom_query
		self.skip_cache = skip_cache

	def run(self):
		# ==========================================
		# 階段 0：檢查原始標題快取 (若非強制重新搜尋)
		# ==========================================
		if not self.skip_cache and not self.custom_query:
			cached_lyrics = lyric_db.get_lyrics_by_raw_title(self.raw_title)
			if cached_lyrics:
				print(f"📦 命中原始標題快取: {self.raw_title}")
				self.signal_done.emit(cached_lyrics)
				return

		track_name = self.raw_title
		artist_name = ""
		self.song_key = self.raw_title.lower() # 預設 key

		# 如果有自定義查詢，直接跳到搜尋階段
		if self.custom_query:
			print(f"🎯 使用使用者定義查詢: {self.custom_query}")
			self._search_lrclib([self.custom_query])
			return

		# ==========================================
		# 階段 0.5：嘗試從 URL 抓取元數據 (精準度最高)
		# ==========================================
		if self.url and self.url.startswith("http"):
			try:
				print(f"🌐 嘗試從 URL 抓取元數據: {self.url}")
				ydl_opts = {'quiet': True, 'noplaylist': True}
				with YoutubeDL(ydl_opts) as ydl:
					info = ydl.extract_info(self.url, download=False)
					# 擴充抓取欄位：artist -> creator -> uploader
					artist_name = info.get('artist') or info.get('creator') or info.get('uploader', '')
					# 擴充抓取欄位：track -> alt_title -> title
					track_name = info.get('track') or info.get('alt_title') or info.get('title', self.raw_title)
					
					if artist_name and track_name and track_name != self.raw_title:
						print(f"✅ 從 URL 獲取成功 -> 歌名: {track_name}, 歌手: {artist_name}")
			except Exception as e:
				print(f"URL 獲取元數據失敗: {e}")

		# ==========================================
		# 階段一：利用 Gemini AI 萃取歌名與歌手 (若元數據仍不足)
		# ==========================================
		# 如果 track_name 還是原始標題，或者沒有歌手資訊，就讓 AI 試試
		if not artist_name or track_name == self.raw_title:
			try:
				client = genai.Client(api_key=self.api_key)
				prompt = (
					f"請從以下 YouTube 影片標題中，精準提取出「歌曲名稱」與「歌手名稱」。\n"
					f"影片標題：「{self.raw_title}」\n"
					"請嚴格輸出 JSON 格式，格式如下：\n"
					'{"title": "歌曲名稱", "artist": "歌手名稱"}\n'
					"如果標題中沒有歌手資訊，artist 請填寫空字串。不要輸出任何其他說明文字。"
				)
				response = client.models.generate_content(model=self.model_name, contents=prompt)
				raw_text = response.text.strip().replace('```json', '').replace('```', '')
				parsed_data = json.loads(raw_text)
				
				track_name = parsed_data.get('title', track_name)
				artist_name = parsed_data.get('artist', artist_name)
				print(f"🧠 AI 解析結果 -> 歌名: {track_name}, 歌手: {artist_name}")
			except Exception as e:
				print(f"Gemini 解析失敗: {e}")

		self.song_key = f"{artist_name} - {track_name}".strip().lower()

		# 🌟 階段 1.5：再次檢查標準化 song_key 快取
		if not self.skip_cache:
			cached_lyrics = lyric_db.get_lyrics_by_song_key(self.song_key)
			if cached_lyrics:
				print(f"📦 命中歌曲名稱快取: {self.song_key}")
				lyric_db.save_lyrics(self.raw_title, self.song_key, cached_lyrics)
				self.signal_done.emit(cached_lyrics)
				return

		# ==========================================
		# 階段二：向 LRCLIB 請求精準歌詞 (多重嘗試機制)
		# ==========================================
		search_queries = []
		search_queries.append(f"{track_name} {artist_name}".strip())
		if artist_name and track_name != self.raw_title:
			search_queries.append(track_name.strip())
		if "/" in track_name:
			search_queries.extend([p.strip() for p in track_name.split("/") if p.strip()])
		
		self._search_lrclib(search_queries)

	def _search_lrclib(self, queries):
		headers = {'User-Agent': 'YouTubeMusicPlayer/1.0 (https://github.com/Jenne14294)'}
		lyrics_found = False

		for query in queries:
			if not query: continue
			try:
				print(f"🔍 嘗試搜尋: {query}")
				url = f"https://lrclib.net/api/search?q={query}"
				res = requests.get(url, headers=headers, timeout=10)
				if res.status_code == 200:
					data = res.json()
					if data and len(data) > 0:
						import re
						best_l = None
						f_t, f_a = "", ""
						for track in data:
							l = track.get('plainLyrics')
							if l:
								if not best_l:
									best_l, f_t, f_a = l, track.get('trackName', ''), track.get('artistName', '')
								if re.search(r'[\u4e00-\u9fff]', l):
									best_l, f_t, f_a = l, track.get('trackName', ''), track.get('artistName', '')
									break
						if best_l:
							final = f"【{f_t}】 - {f_a}\n\n{best_l}"
							lyric_db.save_lyrics(self.raw_title, self.song_key, final)
							self.signal_done.emit(final)
							lyrics_found = True
							break
			except: pass
		
		if not lyrics_found:
			self.signal_done.emit("")

lyric_db = LyricDatabase(DB_FILE)