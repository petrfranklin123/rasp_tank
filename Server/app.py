#!/usr/bin/env python
"""
===============================================================================
МОДУЛЬ app.py — Flask-сервер веб-интерфейса и видеопотока
===============================================================================
НАЗНАЧЕНИЕ:
    1) Раздаёт статику веб-интерфейса из папки dist/ (собранный Vue-клиент);
    2) Отдаёт MJPEG-видеопоток с камеры по адресу /video_feed;
    3) Предоставляет класс webapp — обёртку, через которую WebServer.py и
       APPServer.py управляют режимами компьютерного зрения.

АДРЕСА (маршруты Flask):
    /                          — index.html (главная страница интерфейса)
    /video_feed                — поток кадров multipart/x-mixed-replace (MJPEG)
    /api/img/<filename>        — картинки из dist/img
    /api/img/icon/<filename>   — иконки из dist/img/icon
    /js/<filename>             — JS из dist/js
    /css/<filename>            — CSS из dist/css
    /fonts/<filename>          — шрифты из dist/fonts
    /<filename>                — любой файл из dist/

ПОРТ: 5000 (0.0.0.0 — доступно по сети).
ЗАПУСК: webapp().startthread() — Flask поднимается в отдельном потоке.

СВЯЗЬ С CV:
    Camera (camera_opencv.py) — статический класс с modeSelect.
    webapp.modeselect('findColor')  — переключает режим CV;
    webapp.colorFindSet(H,S,V)      — задаёт диапазон HSV для поиска цвета;
    webapp.modeselectApp('APP')     — признак, что клиент — мобильное приложение
                                      (влияет на цветовое пространство).
===============================================================================
"""
from importlib import import_module
import os
from flask import Flask, render_template, Response, send_from_directory
from flask_cors import *
# import camera driver

from camera_opencv import Camera
import threading
import camera_opencv

app = Flask(__name__)
CORS(app, supports_credentials=True)
camera = Camera()

def gen(camera):
    """Генератор MJPEG-потока.

    Вход:
      camera — объект с методом get_frame(), возвращающим JPEG-байты.
    Выход:
      бесконечная последовательность байтов в формате multipart/x-mixed-replace:
      каждый кадр обрамляется границей --frame и заголовком Content-Type.
    Именно этот генератор используется в Response(...) маршрута /video_feed.
    """
    """Video streaming generator function."""
    while True:
        frame = camera.get_frame()
        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + frame + b'\r\n')

@app.route('/video_feed')
def video_feed():
    """Маршрут видеопотока: отдаёт MJPEG-поток с камеры.

    Вход:  нет (HTTP GET).
    Выход: Response с mimetype='multipart/x-mixed-replace; boundary=frame'.
    Подставляется в атрибут src тега <img> на веб-странице.
    """
    """Video streaming route. Put this in the src attribute of an img tag."""
    return Response(gen(camera),
                    mimetype='multipart/x-mixed-replace; boundary=frame')

dir_path = os.path.dirname(os.path.realpath(__file__))

@app.route('/api/img/<path:filename>')
def sendimg(filename):
    """Отдаёт изображение из dist/img. Вход: filename; Выход: файл."""
    return send_from_directory(dir_path+'/dist/img', filename)

@app.route('/js/<path:filename>')
def sendjs(filename):
    """Отдаёт JS-файл из dist/js. Вход: filename; Выход: файл."""
    return send_from_directory(dir_path+'/dist/js', filename)

@app.route('/css/<path:filename>')
def sendcss(filename):
    """Отдаёт CSS-файл из dist/css. Вход: filename; Выход: файл."""
    return send_from_directory(dir_path+'/dist/css', filename)

@app.route('/api/img/icon/<path:filename>')
def sendicon(filename):
    """Отдаёт иконку из dist/img/icon. Вход: filename; Выход: файл."""
    return send_from_directory(dir_path+'/dist/img/icon', filename)

@app.route('/fonts/<path:filename>')
def sendfonts(filename):
    """Отдаёт шрифт из dist/fonts. Вход: filename; Выход: файл."""
    return send_from_directory(dir_path+'/dist/fonts', filename)

@app.route('/<path:filename>')
def sendgen(filename):
    """Отдаёт произвольный файл из dist/ (универсальный маршрут).
    Вход: filename; Выход: файл или 404."""
    return send_from_directory(dir_path+'/dist', filename)

@app.route('/')
def index():
    """Главная страница веб-интерфейса (dist/index.html)."""
    return send_from_directory(dir_path+'/dist', 'index.html')

class webapp:
    """Обёртка над Flask-приложением для запуска в потоке и управления CV.

    Методы:
      modeselect(mode)        — режим CV: 'none','findColor','watchDog','findlineCV'
      modeselectApp(mode)     — пометить источник как мобильное приложение ('APP')
      colorFindSet(H,S,V)     — диапазон HSV для поиска цвета (веб-клиент)
      colorFindSetApp(H,S,V)  — то же для мобильного приложения
      thread()                — блокирующий запуск Flask (порт 5000)
      startthread()           — запуск Flask в отдельном потоке (демон=False)
    """
    def __init__(self):
        """Сохраняет ссылку на общий объект камеры."""
        self.camera = camera

    def modeselect(self, modeInput):
        """Переключает режим обработки кадров (статический атрибут Camera).

        Вход: modeInput — строка режима ('none'/'findColor'/'watchDog'/'findlineCV').
        Выход: нет.
        """
        Camera.modeSelect = modeInput

    def modeselectApp(self, modeInput):
        """Сообщает camera_opencv, что клиент — приложение (APPMode).

        Вход: modeInput — например 'APP'.
        Выход: нет.
        Влияет на цветовое пространство в findColor (RGB вместо HSV).
        """
        camera_opencv.APPMode = modeInput

    def colorFindSet(self, H, S, V):
        """Задаёт диапазон HSV для поиска цвета (веб-клиент).

        Вход: H, S, V — базовый цвет (0..255).
        Выход: нет. Диапазон рассчитывается в Camera.colorFindSet().
        """
        camera.colorFindSet(H, S, V)

    def colorFindSetApp(self, H, S, V):
        """Задаёт диапазон HSV для поиска цвета (мобильное приложение).

        Вход: H, S, V — базовый цвет (0..255).
        Выход: нет.
        """
        camera.colorFindSetApp(H, S, V)

    def thread(self):
        """Блокирующий запуск Flask на 0.0.0.0:5000 с поддержкой нескольких
        одновременных клиентов (threaded=True)."""
        app.run(host='0.0.0.0', port=5000,threaded=True)

    def startthread(self):
        """Запускает Flask в фоновом потоке.

        Вход/выход: нет.
        daemon=False — поток не завершается при выходе из main, поэтому
        процесс продолжает жить, пока работает Flask.
        """
        fps_threading=threading.Thread(target=self.thread)         #Define a thread for FPV and OpenCV
        # fps_threading.setDaemon(False)                             #'True' means it is a front thread,it would close when the mainloop() closes
        fps_threading.daemon = False
        fps_threading.start()                                     #Thread starts


if __name__ == "__main__":
    # Автономный запуск: только веб-интерфейс + видеопоток.
    WEB = webapp()
    try:
        WEB.startthread()
    except:
        print("exit")