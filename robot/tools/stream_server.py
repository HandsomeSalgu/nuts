"""ROS 이미지 토픽을 MJPEG로 웹에 송출한다.

사용: python3 stream_server.py <image topic> <bind host> <port>
브라우저: http://<host>:<port>/
"""

import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Image

TOPIC, HOST, PORT = sys.argv[1], sys.argv[2], int(sys.argv[3])
latest = {"jpg": None, "n": 0}
cond = threading.Condition()

PAGE = b"""<!doctype html><html><head><meta charset="utf-8"><title>Gazebo stream</title></head>
<body style="margin:0;background:#111;color:#ccc;font-family:sans-serif">
<img src="/stream" style="display:block;width:100%;max-width:1280px;margin:auto">
</body></html>"""


class Sub(Node):
    def __init__(self):
        super().__init__("mjpeg_stream")
        self.create_subscription(Image, TOPIC, self.cb, 1)

    def cb(self, m):
        a = np.frombuffer(m.data, np.uint8).reshape(m.height, m.width, -1)
        if m.encoding == "rgb8":
            a = cv2.cvtColor(a, cv2.COLOR_RGB2BGR)
        ok, j = cv2.imencode(".jpg", a, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if ok:
            with cond:
                latest["jpg"], latest["n"] = j.tobytes(), latest["n"] + 1
                cond.notify_all()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(PAGE)
        elif self.path == "/stream":
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            seen = -1
            try:
                while True:
                    with cond:
                        cond.wait_for(lambda s=seen: latest["n"] != s, timeout=5)
                        j, seen = latest["jpg"], latest["n"]
                    if j is None:
                        continue
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n")
                    self.wfile.write(b"Content-Length: %d\r\n\r\n" % len(j) + j + b"\r\n")
            except (BrokenPipeError, ConnectionResetError):
                pass
        else:
            self.send_error(404)

    def log_message(self, *args):
        pass


def main():
    rclpy.init()
    node = Sub()
    threading.Thread(target=rclpy.spin, args=(node,), daemon=True).start()
    print(f"streaming {TOPIC} on http://{HOST}:{PORT}/", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
