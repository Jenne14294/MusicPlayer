import os
import sys

# EXE 和 Python 執行時，都以程式所在目錄為基準
if getattr(sys, 'frozen', False):
    SCRIPT_DIR = os.path.dirname(sys.executable)
else:
    SCRIPT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CONFIG_FILE = os.path.join(SCRIPT_DIR, "config.json")
DB_FILE = os.path.join(SCRIPT_DIR, "music_player.db")
LOG_FILE = os.path.join(SCRIPT_DIR, "log.txt")