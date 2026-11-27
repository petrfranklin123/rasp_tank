#!/usr/bin/env/python3
# File name   : OLED.py
# Website     : www.Adeept.com
# Author      : Adeept
# Date		  : 2025/03/12

"""
===============================================================================
МОДУЛЬ OLED.py — дисплей SSD1306 (128x64, I2C)
===============================================================================
НАЗНАЧЕНИЕ:
    Выводит на маленький OLED-экран 5 строк текста: имя, IP, режим сети,
    текущую функцию и произвольное сообщение (например, заряд батареи).

АППАРАТНАЯ ЧАСТЬ:
    I2C-шина 1, адрес 0x3C, контроллер SSD1306 (128x64).
    Библиотека: luma.oled.

АРХИТЕКТУРА:
    Класс OLED_ctrl — поток. Он НЕ перерисовывает экран постоянно:
    экран обновляется один раз после каждого screen_show(), после чего
    поток усыпляется (pause). Это экономит CPU и убирает мерцание.

ГЛОБАЛЬНЫЕ ТЕКСТОВЫЕ ПЕРЕМЕННЫЕ (5 строк экрана):
    text_1 — строка 1 (y=0)  — обычно имя/бренд ('ADEEPT.COM')
    text_2 — строка 2 (y=10) — IP-адрес
    text_3 — строка 3 (y=20) — режим сети (Station/AP)
    text_4 — строка 4 (y=40) — текущая функция (FindColor, POLICE, ...)
    text_5 — строка 5 (y=50) — сообщение (например 'bat level:75%')

ПРИМЕЧАНИЕ:
    Модуль импортируется несколькими модулями (WebServer, APPServer,
    GUIServer, Voltage), и каждый создаёт СВОЙ экземпляр OLED_ctrl.
    На практике работает тот, что стартовал первым/последним — при
    доработках лучше сделать единый синглтон.
===============================================================================
"""

from luma.core.interface.serial import i2c
from luma.core.render import canvas
from luma.oled.device import ssd1306
import time
import threading

text_1 = 'Adeept.COM'
text_2 = 'IP:CONNECTING'
text_3 = 'Network Mode'
text_4 = 'FUNCTION OFF'
text_5 = 'Message:None'


class OLED_ctrl(threading.Thread):
	"""Поток отрисовки OLED-экрана.

	Использование:
	    screen = OLED_ctrl()
	    screen.start()                 # запустить поток
	    screen.screen_show(1, 'ADEEPT.COM')   # изменить строку 1 и перерисовать
	"""
	def __init__(self, *args, **kwargs):
		"""Открывает I2C и создаёт устройство ssd1306.

		Вход:  *args/**kwargs — для threading.Thread.
		Выход: объект (поток не запущен).
		"""
		super(OLED_ctrl, self).__init__(*args, **kwargs)
		self.serial = i2c(port=1, address=0x3C)
		self.device = ssd1306(self.serial, rotate=0)
		self.__flag = threading.Event()
		self.__flag.set()	  
		self.__running = threading.Event()	
		self.__running.set()	

	def run(self):
		"""Тело потока: пока __running установлен, ждёт __flag и
		перерисовывает все 5 строк. После отрисовки сам вызывает pause(),
		поэтому экран обновляется только по запросу screen_show().

		Вход/выход: нет.
		"""
		while self.__running.is_set():
			self.__flag.wait()	
			with canvas(self.device) as draw:
				draw.text((0, 0), text_1, fill="white")
				draw.text((0, 10), text_2, fill="white")
				draw.text((0, 20), text_3, fill="white")
				draw.text((0, 40), text_4, fill="white")
				draw.text((0, 50), text_5, fill="white")

			self.pause()

	def pause(self):
		"""Приостанавливает перерисовку (поток засыпает на __flag.wait())."""
		self.__flag.clear()	

	def resume(self):
		"""Разрешает перерисовку (поток проснётся и нарисует экран)."""
		self.__flag.set()	

	def stop(self):
		"""Останавливает поток полностью (выход из run())."""
		self.__flag.set()	  
		self.__running.clear()		

	def screen_show(self, position, text):
		"""Меняет одну из пяти строк и инициирует перерисовку.

		Вход:
		  position — номер строки: 1..5 (1 — самая верхняя, y=0).
		             position=6 не используется в run() и НЕ отображается
		             (так вызывают Voltage.py/WebServer.py для батареи —
		             фактически эта строка на экран не попадает).
		  text     — новый текст строки (str).
		Выход: нет.
		"""
		global text_1, text_2, text_3, text_4,text_5
		if position == 1:
			text_1 = text
		elif position == 2:
			text_2 = text
		elif position == 3:
			text_3 = text
		elif position == 4:
			text_4 = text
		elif position == 5:
			text_5 = text
		self.resume()

if __name__ == '__main__':
	# Самопроверка: вывести имя и держать поток живым.
	screen = OLED_ctrl()
	screen.start()
	screen.screen_show(1, 'GEWBOT.COM')
	while 1:
		time.sleep(10)
		pass
