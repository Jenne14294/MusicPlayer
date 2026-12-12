
import os
import sys
import logging
from logging.handlers import RotatingFileHandler


class LogManager:
    def __init__(self):
        # EXE 和 Python 執行時，都將 log.txt 放在程式所在目錄
        if getattr(sys, 'frozen', False):
            base_dir = os.path.dirname(sys.executable)
        else:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

        self.log_path = os.path.join(base_dir, 'log.txt')

        # 每次啟動清空 log
        try:
            open(self.log_path, 'w', encoding='utf-8').close()
        except Exception as e:
            print(f'清空 log 失敗：{e}')

        self.logger = logging.getLogger('MusicPlayer')
        self.logger.setLevel(logging.DEBUG)
        self.logger.propagate = False

        # 避免重複建立 Handler
        if not self.logger.handlers:
            handler = RotatingFileHandler(
                self.log_path,
                mode = 'w',
                maxBytes = 5 * 1024 * 1024,
                backupCount = 3,
                encoding = 'utf-8'
            )

            formatter = logging.Formatter(
                '[%(asctime)s] [%(name)s] [%(levelname)s] %(message)s',
                datefmt='%Y-%m-%d %H:%M:%S'
            )

            handler.setFormatter(formatter)
            self.logger.addHandler(handler)

    def info(self, module, message):
        self.logger.info(f'[{module}] {message}')

    def warning(self, module, message):
        self.logger.warning(f'[{module}] {message}')

    def error(self, module, message):
        self.logger.error(f'[{module}] {message}')

    def exception(self, module, message):
        self.logger.exception(f'[{module}] {message}')


# 全專案共用同一個 LogManager
log = LogManager()