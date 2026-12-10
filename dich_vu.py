"""Các đối tượng nói chuyện với dịch vụ ngoài: Spotify, chỉ số VN-Index (market), bảng giá (prices) và bot Telegram.

app.py tạo chúng một lần khi trang chạy. Mọi nơi đọc qua module này (dich_vu.price_board), nên kiểm thử và bản chạy thử
chỉ cần thay ở một chỗ.
"""
spotify_client = None
market_client = None
price_board = None
telegram_client = None
