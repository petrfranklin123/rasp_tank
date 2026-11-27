"""
===============================================================================
МОДУЛЬ Client/Footage-GUI.py — окно видео ПК-клиента (ZeroMQ)
===============================================================================
НАЗНАЧЕНИЕ:
    Принимает кадры от робота (FPV.py) по ZeroMQ и показывает их в окне
    OpenCV "Stream". Запускается из GUI.py (run_open) как отдельный процесс.

ПРОТОКОЛ:
    ZeroMQ PAIR, сторона BIND: tcp://*:5555 (робот подключается как CONNECT).
    Сообщение — строка base64(JPEG).

ОКНО:
    Размер 640x480, пропорции сохраняются (WINDOW_KEEPRATIO).
    Выход — клавиша q/ESC или закрытие окна (waitKey).

ПРИМЕЧАНИЕ:
    Робот отправляет кадры по адресу IP компьютера, поэтому на ПК этот
    скрипт должен быть запущен ДО включения FPV-потока на роботе.
===============================================================================
"""

import cv2
import zmq
import base64
import numpy as np

context = zmq.Context()
footage_socket = context.socket(zmq.PAIR)
footage_socket.bind('tcp://*:5555')
#footage_socket.setsockopt_string(zmq.SUBSCRIBE, '')
cv2.namedWindow('Stream',flags=cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO)
cv2.resizeWindow('Stream', width=640, height=480)
font = cv2.FONT_HERSHEY_SIMPLEX

while True:
	frame = footage_socket.recv_string()
	img = base64.b64decode(frame)
	npimg = np.frombuffer(img, dtype=np.uint8)
	source = cv2.imdecode(npimg, 1)
	cv2.imshow("Stream", source)
	cv2.waitKey(1)