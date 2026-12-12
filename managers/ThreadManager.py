
import time
from yt_dlp import YoutubeDL
from PyQt5.QtCore import QThread, pyqtSignal


class MusicPlayerThread(QThread):
    play_success = pyqtSignal(str, bool, dict)
    play_failed = pyqtSignal(str)

    def __init__(self, entry, parent=None):
        super().__init__(parent)
        self.entry = entry
        self.temp_filepath = None

    def run(self):
        url = self.entry['url']

        if not url.startswith(('http://', 'https://')):
            self.play_success.emit(url, False, {})
            return

        ydl_opts = {
            'format': 'bestaudio/best',
            'noplaylist': True,
            'quiet': True,
        }

        try:
            with YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                stream_url = info.get('url')
                http_headers = info.get('http_headers') or {}

                if not stream_url:
                    raise RuntimeError('yt-dlp 沒有取得可播放的串流網址。')

                self.play_success.emit(stream_url, False, http_headers)

        except Exception as e:
            self.play_failed.emit(f'播放失敗：{e}')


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
    status_updated = pyqtSignal(int, int, object)

    def __init__(self, player):
        super().__init__()
        self.player = player
        self.is_running = True

    def run(self):
        while self.is_running:
            if self.player:
                try:
                    current = self.player.get_time()
                    length = self.player.get_length()
                    state = self.player.get_state()
                    self.status_updated.emit(current, length, state)
                except Exception as e:
                    print(f'VLC Worker Error: {e}')

            time.sleep(0.2)

    def stop(self):
        self.is_running = False
        self.wait()
