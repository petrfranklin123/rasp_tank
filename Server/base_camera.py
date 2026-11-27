"""
===============================================================================
МОДУЛЬ base_camera.py — базовый класс камеры с фоновым потоком захвата
===============================================================================
НАЗНАЧЕНИЕ:
    Абстрактный каркас для видеопотока: фоновый поток непрерывно получает
    кадры от камеры (через frames()) и публикует последний кадр всем
    клиентам (Flask-поток видеопотока, обработчики OpenCV).

АРХИТЕКТУРА (модель "последний кадр"):
    * BaseCamera.thread  — единственный фоновый поток чтения камеры;
    * BaseCamera.frame   — последний полученный кадр (общий для всех клиентов);
    * BaseCamera.event   — CameraEvent: будит клиентов при появлении нового кадра.

    Клиент вызывает get_frame(): ждёт нового кадра (event.wait), затем
    очищает событие (event.clear) и получает кадр. Так каждый клиент
    получает "свежий" кадр, но все читают один и тот же поток камеры —
    это экономит ресурсы (камера не открывается для каждого клиента).

КАК НАСЛЕДОВАТЬ:
    class Camera(BaseCamera):
        @staticmethod
        def frames():
            while True:
                yield frame_bytes   # кадр в JPEG (bytes)
    Обязательно реализовать статический метод frames().

ОСОБЕННОСТЬ:
    Механизм остановки потока при отсутствии клиентов (10 секунд) закомментирован
    (см. конец _thread) — поток работает постоянно.
===============================================================================
"""

import time
import threading
import cv2
try:
    from greenlet import getcurrent as get_ident
except ImportError:
    try:
        from thread import get_ident
    except ImportError:
        from _thread import get_ident


class CameraEvent(object):
    """Событие "появился новый кадр", рассчитанное на несколько клиентов.

    У каждого клиентского потока — собственный threading.Event и метка
    времени. set() будит всех, кто ждёт; клиент, который не обработал
    кадр дольше 5 секунд, считается "мёртвым" и удаляется.
    """
    def __init__(self):
        """Создаёт пустой словарь клиентов: {идентификатор_потока: [Event, время]}."""
        self.events = {}

    def wait(self):
        """Ждёт следующий кадр (вызывается из потока клиента).

        Вход:  нет.
        Выход: True, когда кадр доступен.
        При первом вызове из потока регистрирует его как нового клиента.
        """
        ident = get_ident()
        if ident not in self.events:
            # this is a new client
            # add an entry for it in the self.events dict
            # each entry has two elements, a threading.Event() and a timestamp
            self.events[ident] = [threading.Event(), time.time()]
        return self.events[ident][0].wait()

    def set(self):
        """Сигнализирует всем клиентам, что доступен новый кадр
        (вызывается из потока камеры).

        Вход/выход: нет.
        Клиентам, которые ещё не обработали предыдущий кадр, событие не
        переустанавливается; если "зависание" длится >5 с — клиент удаляется.
        """
        now = time.time()
        remove = None
        for ident, event in self.events.items():
            if not event[0].isSet():
                # if this client's event is not set, then set it
                # also update the last set timestamp to now
                event[0].set()
                event[1] = now
            else:
                # if the client's event is already set, it means the client
                # did not process a previous frame
                # if the event stays set for more than 5 seconds, then assume
                # the client is gone and remove it
                if now - event[1] > 5:
                    remove = ident
        if remove:
            del self.events[remove]

    def clear(self):
        """Сбрасывает событие текущего клиента после обработки кадра.

        Вход/выход: нет.
        """
        self.events[get_ident()][0].clear()


class BaseCamera(object):
    """Базовый класс камеры.

    Классовые (общие для всех экземпляров) атрибуты:
      thread      — фоновый поток камеры (один на процесс);
      frame       — последний кадр;
      last_access — время последнего запроса кадра;
      event       — объект CameraEvent.
    """
    thread = None  # background thread that reads frames from camera
    frame = None  # current frame is stored here by background thread
    last_access = 0  # time of last client access to the camera
    event = CameraEvent()

    def __init__(self):
        """Запускает фоновый поток камеры (если он ещё не запущен) и ждёт
        первый кадр.

        Вход:  нет.
        Выход: объект камеры, готовый отдавать кадры через get_frame().
        Поток создаётся только ОДИН раз на класс — повторные экземпляры
        используют уже существующий.
        """
        if BaseCamera.thread is None:
            BaseCamera.last_access = time.time()

            # start background frame thread
            BaseCamera.thread = threading.Thread(target=self._thread)
            BaseCamera.thread.start()

            # wait until frames are available
            while self.get_frame() is None:
                time.sleep(0)

    def get_frame(self):
        """Возвращает текущий кадр, дожидаясь появления нового.

        Вход:  нет.
        Выход: bytes — JPEG-кадр (то, что вернул frames()).
        Обновляет last_access (время последнего обращения клиента).
        """
        BaseCamera.last_access = time.time()

        # wait for a signal from the camera thread
        BaseCamera.event.wait()
        BaseCamera.event.clear()

        return BaseCamera.frame

    @staticmethod
    def frames():
        """Генератор кадров — ДОЛЖЕН быть переопределён в подклассе.

        Вход/выход: нет. Базовый класс выбрасывает RuntimeError.
        """
        """"Generator that returns frames from the camera."""
        raise RuntimeError('Must be implemented by subclasses.')

    @classmethod
    def _thread(cls):
        """Фоновый поток: читает кадры из cls.frames() и публикует их.

        Вход/выход: нет.
        Для каждого кадра: сохраняет его в BaseCamera.frame, будит клиентов
        (event.set()) и отдаёт управление (time.sleep(0)).
        Механизм авто-остановки при отсутствии клиентов отключён (закомментирован).
        """
        """Camera background thread."""
        print('Starting camera thread.')
        frames_iterator = cls.frames()
        for frame in frames_iterator:
            BaseCamera.frame = frame
            BaseCamera.event.set()  # send signal to clients
            time.sleep(0)

            # if there hasn't been any clients asking for frames in
            # the last 10 seconds then stop the thread
            # if time.time() - BaseCamera.last_access > 10:
            #     frames_iterator.close()
            #     print('Stopping camera thread due to inactivity.')
            #     break
        BaseCamera.thread = None
