"""Hellrider — local voice changer & soundboard for Discord."""

APP_NAME = "Hellrider"
VERSION = "4.12.0"

SR = 48000            # internal sample rate (D12)
DEFAULT_BLOCK = 256   # frames per block (D14)
BLOCK_CHOICES = (128, 256, 512, 1024)
DEFAULT_PORT = 8787
