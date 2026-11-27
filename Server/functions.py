#!/usr/bin/env python3
# File name   : functions.py
# Description : Control Functions
"""
===============================================================================
МОДУЛЬ functions.py — автономные режимы поведения робота
===============================================================================
НАЗНАЧЕНИЕ:
    Реализует три "интеллектуальных" режима, работающих в отдельном потоке:
      1) 'Automatic'    — автопилот: едет вперёд, объезжает препятствия
                          по ультразвуковому дальномеру;
      2) 'trackLine'    — движение по линии (три инфракрасных датчика);
      3) 'keepDistance' — держит заданную дистанцию до препятствия.

АППАРАТНАЯ ЧАСТЬ:
    * ультразвуковой дальномер — через ultra.checkdist() (GPIO23/24);
    * три датчика линии — GPIO22 (левый), GPIO27 (средний), GPIO17 (правый);
    * ходовые моторы — через move.py.

АРХИТЕКТУРА:
    Класс Functions — поток. Поток спит на __flag.wait(), пока режим не
    выбран. run() в цикле вызывает functionGoing(), который по значению
    self.functionMode выбирает обработчик.

СОСТОЯНИЯ (functionMode):
    'none'        — режим выключен (pause());
    'Automatic'   — автопилот;
    'trackLine'   — линия;
    'keepDistance'— дистанция.

КОНСТАНТЫ (меняйте для настройки поведения):
    TL_Speed   = 40  — скорость движения по линии (%);
    auto_speed = 55  — скорость в режимах Automatic/KeepDistance (%);
    rangeKeep  = 30  — желаемая дистанция в keepDistance (см);
    scanRange  = 100 — максимальный радиус сканирования (см);
    scanList         — результаты сканирования: [лево, право, центр];
    turnWiggle = 200 — зарезервировано.

ВАЖНО:
    move.setup() вызывается на уровне модуля при импорте (см. ниже), чтобы
    моторы были готовы к работе сразу.
===============================================================================
"""

import time
import threading
import os
import ultra
import Kalman_filter
import move
import RPIservo
from gpiozero import InputDevice
last_status = 0

scGear = RPIservo.ServoCtrl()
scGear.start()
TL_Speed = 40
auto_speed = 55
move.setup()

curpath = os.path.realpath(__file__)
thisPath = "/" + os.path.dirname(curpath)

def num_import_int(initial):       
	"""Читает числовое значение стартовой позиции сервопривода прямо из
	исходного текста RPIservo.py.

	Вход:
	  initial — префикс строки, например 'init_pwm0 = '.
	Выход:
	  int — число из этой строки (например 90).

	ЗАЧЕМ: RPIservo.py хранит init_pwmN в виде текста, а WebServer.py
	перезаписывает эти строки при калибровке. Так functions.py всегда
	получает актуальные значения.
	"""
	global r
	with open(thisPath+"/RPIservo.py") as f:
		for line in f.readlines():
			if(line.find(initial) == 0):
				r=line
	begin=len(list(initial))
	snum=r[begin:]
	n=int(snum)
	return n

pwm0_direction = 1
pwm0_init = num_import_int('init_pwm0 = ')
pwm0_max  = 180
pwm0_min  = 0
pwm0_pos  = pwm0_init

pwm1_direction = 1
pwm1_init = num_import_int('init_pwm1 = ')
pwm1_max  = 180
pwm1_min  = 0
pwm1_pos  = pwm1_init

pwm2_direction = 1
pwm2_init = num_import_int('init_pwm2 = ')
pwm2_max  = 180
pwm2_min  = 0
pwm2_pos  = pwm2_init

line_pin_left = 22
line_pin_middle = 27
line_pin_right = 17


class Functions(threading.Thread):
	"""Поток автономных режимов.

	Использование:
	    fuc = Functions(); fuc.setup(); fuc.start()
	    fuc.automatic()     # включить автопилот
	    fuc.pause()         # выключить
	"""
	def __init__(self, *args, **kwargs):
		"""Задаёт параметры режимов и создаёт событие синхронизации.

		Вход:  *args/**kwargs — для threading.Thread.
		Выход: объект (поток не запущен).

		Параметры:
		  scanNum     — сколько направлений сканировать (зарезервировано);
		  scanList    — [лево, право, центр] — результаты замеров;
		  rangeKeep   — дистанция удержания (см);
		  scanRange   — максимальная дистанция сканирования (см);
		  scanServo   — канал серво для поворота дальномера (зарезервировано);
		  turnServo   — канал серво поворота (зарезервировано);
		  turnWiggle  — скорость поворота (зарезервировано).
		"""
		self.functionMode = 'none'
		self.steadyGoal = 0

		self.scanNum = 3
		self.scanList = [0,0,0]
		self.scanPos = 1
		self.scanDir = 1
		self.rangeKeep = 30
		self.scanRange = 100
		self.scanServo = 1
		self.turnServo = 2
		self.turnWiggle = 200

		super(Functions, self).__init__(*args, **kwargs)
		self.__flag = threading.Event()
		self.__flag.clear()

	def setup(self):
		"""Инициализирует три инфракрасных датчика линии.

		Вход/выход: нет.
		Создаёт глобальные track_line_left / track_line_middle / track_line_right
		(InputDevice — читаем .value: 0 = линия/чёрное, 1 = белое, в зависимости
		от типа датчика и настройки).
		Вызывать ДО запуска режима 'trackLine'.
		"""
		global track_line_left, track_line_middle,track_line_right
		track_line_left = InputDevice(pin=line_pin_left)
		track_line_middle = InputDevice(pin=line_pin_middle)
		track_line_right = InputDevice(pin=line_pin_right)

	def pause(self):
		"""Выключает текущий режим: останавливает моторы и усыпляет поток.

		Вход/выход: нет.
		"""
		self.functionMode = 'none'
		move.motorStop()
		self.__flag.clear()

	def resume(self):
		"""Будит поток (разрешает выполнение functionGoing())."""
		self.__flag.set()

	def automatic(self):
		"""Включает режим автопилота 'Automatic'."""
		self.functionMode = 'Automatic'
		self.resume()

	def trackLine(self):
		"""Включает режим движения по линии 'trackLine'."""
		self.functionMode = 'trackLine'
		self.resume()

	def keepDistance(self):
		"""Включает режим удержания дистанции 'keepDistance'."""
		self.functionMode = 'keepDistance'
		self.resume()

	def trackLineProcessing(self):
		"""Один такт движения по линии.

		Вход/выход: нет.

		Как читаются датчики:
		  status_left/middle/right = 0 или 1 (InputDevice.value);
		  current_status — битовая маска: (left<<2)|(middle<<1)|right.

		Логика (если средний датчик на линии = 0):
		  0 0 1 -> правая коррекция (trackingMove right)
		  1 0 0 -> левая коррекция  (trackingMove left)
		  иначе -> едем прямо;
		если средний датчик НЕ на линии (1) — аналогично, но по крайним.

		ВНИМАНИЕ: если состояние не изменилось с прошлого такта, функция
		выходит сразу (last_status) — это снижает нагрузку, но означает,
		что команда движения отправляется только при СМЕНЕ состояния.
		"""
		global last_status
		status_right = track_line_right.value
		status_middle = track_line_middle.value
		status_left = track_line_left.value
		current_status = (status_left << 2) | (status_middle << 1) | status_right

		if last_status == current_status:
			return

		last_status = current_status

		if status_middle == 0:
			if status_left == 0 and status_right == 1:    # 0 0 1   right
				move.trackingMove(TL_Speed,1,"right")
			elif status_left == 1 and status_right == 0:  # 1 0 0 left
				move.trackingMove(TL_Speed,1,"left")
			else:									 # 0 0 0 or 1 0 1
				move.trackingMove(TL_Speed,-1,"mid")
		else:
			if status_left == 0 and status_right == 1:	#011
				move.trackingMove(TL_Speed,1,"right")
			elif status_left == 1 and status_right == 0:	#110
				move.trackingMove(TL_Speed,1,"left")
			else:	#010 or 111
				move.trackingMove(TL_Speed,-1,"mid")
		print(status_left,status_middle,status_right)
		time.sleep(0.1)


	def distRedress(self): 
		"""Устойчивый замер дистанции: несколько раз читает дальномер и
		отбрасывает "пустые" показания (> 900 см — нет эха).

		Вход:  нет.
		Выход: float — расстояние в см, округлённое до 0.01.

		Логика: пока dist > 900, считаем "промахи" (mark). Прекращаем,
		когда получили нормальное значение (<900) или набрали >5 промахов.
		"""
		mark = 0
		distValue = ultra.checkdist()
		while True:
			distValue = ultra.checkdist()
			if distValue > 900:
				mark +=  1
			elif mark > 5 or distValue < 900:
					break
			print(distValue)
		return round(distValue,2)

	def automaticProcessing(self):
		"""Один такт автопилота (объезд препятствий).

		Вход/выход: нет.

		Алгоритм:
		  dist >= 40 см        -> ехать вперёд;
		  20 < dist < 40 см    -> измерить дистанцию слева и справа,
		                          повернуть в сторону, где свободнее;
		  dist <= 20 см        -> отъехать назад.

		Использует self.scanList = [лево, право, центр] для сравнения.
		"""
		print('automaticProcessing')
		dist = self.distRedress()
		print(dist, "cm")
		if dist >= 40:			
			move.move(auto_speed, -1, "mid")
			time.sleep(0.2)
		elif dist > 20 and dist < 40:	
			distMid = self.distRedress()
			self.scanList[2] = distMid
			move.move(auto_speed, 1, "left")
			time.sleep(0.5)
			distLeft = self.distRedress()
			self.scanList[0] = distLeft
			if self.scanList[0] > self.scanList[2]:
				move.move(auto_speed, -1, "mid")
				time.sleep(0.2)

			move.move(auto_speed, 1, "right")
			time.sleep(1)
			distRight = self.distRedress()
			self.scanList[1] = distRight
			if self.scanList[1] > self.scanList[2]:
				move.move(auto_speed, -1, "mid")
				time.sleep(0.2)
		else:		
			move.move(auto_speed, 1, "mid")
			print("Back")
			time.sleep(0.4)

	def keepDisProcessing(self):
		"""Один такт режима "держать дистанцию".

		Вход/выход: нет.
		Если расстояние >= rangeKeep (30 см) — едем вперёд,
		если меньше — отъезжаем назад.
		"""
		distanceGet = self.distRedress()
		if distanceGet >= self.rangeKeep:
			move.move(auto_speed, -1, "mid")
		elif distanceGet < self.rangeKeep:
			move.move(auto_speed, 1, "mid")
		time.sleep(0.2)

	def functionGoing(self):
		"""Диспетчер режимов: вызывается потоком в цикле."""
		if self.functionMode == 'none':
			self.pause()
		elif self.functionMode == 'Automatic':
			self.automaticProcessing()
		elif self.functionMode == 'trackLine':
			self.trackLineProcessing()
		elif self.functionMode == 'keepDistance':
			self.keepDisProcessing()

	def run(self):
		"""Тело потока: ждёт resume() и выполняет выбранный режим."""
		while 1:
			self.__flag.wait()
			self.functionGoing()
			pass


if __name__ == '__main__':
	# Самопроверка: режим удержания дистанции до Ctrl+C.
	try:
		fuc=Functions()
		fuc.setup()
		while True:
			fuc.keepDisProcessing()
	except KeyboardInterrupt:
			move.motorStop()
