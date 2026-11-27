#!/usr/bin/env python3
# File name   : RPiservo.py
# Description : Multi-threaded Control Servos

"""
===============================================================================
МОДУЛЬ RPIservo.py — многопоточное управление сервоприводами (PCA9685)
===============================================================================
НАЗНАЧЕНИЕ:
    Управляет сервоприводами робота через ШИМ-драйвер PCA9685 (I2C, 0x5F).
    Каждый экземпляр ServoCtrl — это ОТДЕЛЬНЫЙ ПОТОК, который плавно
    "доводит" сервоприводы до целевых углов, не блокируя основной код.

КАРТА КАНАЛОВ (как используется в этом роботе):
    канал 0 — H1: "плечо" (arm)           maxPos 180 / minPos 0
    канал 1 — H2: "кисть" (hand)          maxPos 180 / minPos 0
    канал 2 — P : поворот камеры влево/вправо (pan)  maxPos 180 / minPos 0
    канал 3 — G : клешня (grab)           maxPos 180 / minPos 85
    канал 4 — T : наклон камеры вверх/вниз (tilt)    maxPos 100 / minPos 75
    каналы 5..7 — резерв

ГЛОБАЛЬНЫЕ ПЕРЕМЕННЫЕ init_pwm0..init_pwm7:
    Стартовые (средние) углы сервоприводов. Значения считываются модулем
    functions.py функцией num_import_int() прямо из текста ЭТОГО файла,
    а WebServer.replace_num() перезаписывает строки "init_pwmN = ..." при
    калибровке из веб-интерфейса. Поэтому формат этих строк менять нельзя!

РЕЖИМЫ РАБОТЫ (scMode):
    'init'    — установка всех сервоприводов в initPos (moveInit);
    'auto'    — плавный переход к goalPos за фиксированное время scTime (moveAuto);
    'certain' — переход к goalPos с заданной скоростью (moveCert);
    'wiggle'  — непрерывное вращение одного серво ("качели") до stopWiggle (moveWiggle).

СИНХРОНИЗАЦИЯ ПОТОКА:
    threading.Event __flag: set() = поток работает (resume), clear() = спит (pause).
    Все публичные методы, меняющие цель, вызывают resume(); когда цель
    достигнута, поток сам вызывает pause() и засыпает до следующей команды.
===============================================================================
"""

from __future__ import division
import time
from board import SCL, SDA
import busio
from adafruit_motor import servo
from adafruit_pca9685 import PCA9685
import threading

# --- Стартовые углы (их читает/перезаписывает functions.py и WebServer.py) ---
init_pwm0 = 90
init_pwm1 = 90
init_pwm2 = 90
init_pwm3 = 90

init_pwm4 = 90
init_pwm5 = 90
init_pwm6 = 90
init_pwm7 = 90

servo_num = 8
i2c = None

class ServoCtrl(threading.Thread):
    """Поток управления сервоприводами. Один экземпляр = один поток,
    который двигает ВСЕ 8 каналов (или только один — в режиме wiggle).

    Типичное использование (как в WebServer.py):
        scGear = ServoCtrl(); scGear.moveInit()   # выставить средние углы
        P_sc   = ServoCtrl(); P_sc.start()        # отдельный поток для pan
        P_sc.singleServo(2, -1, 2)                # крутить канал 2 влево
        P_sc.stopWiggle()                         # остановить
    """
    def __init__(self, *args, **kwargs):
        """Инициализация: открывает I2C, настраивает PCA9685 на 50 Гц и
        заполняет внутренние массивы состояний для 8 сервоприводов.

        Вход:  *args/**kwargs — передаются в threading.Thread.
        Выход: объект ServoCtrl (поток ещё НЕ запущен — нужен .start()).
        """
        self.i2c = busio.I2C(SCL, SDA)
        # Create a simple PCA9685 class instance.
        self.pwm_servo = PCA9685(self.i2c, address=0x5f) #default 0x40
        self.pwm_servo.frequency = 50

        # Направление вращения каждого канала (1 или -1) — для инверсии логики.
        self.sc_direction = [1,1,1,1, 1,1,1,1]
        # Стартовые позиции (из глобальных init_pwmN).
        self.initPos = [init_pwm0,init_pwm1,init_pwm2,init_pwm3,
                        init_pwm4,init_pwm5,init_pwm6,init_pwm7]
        # Цель, к которой сейчас движется серво.
        self.goalPos = [90,90,90,90, 90,90,90,90]
        # Текущая позиция.
        self.nowPos  = [90,90,90,90, 90,90,90,90]
        # Позиция с плавающей точкой для плавного приращения (moveCert/moveWiggle).
        self.bufferPos  = [90.0,90.0,90.0,90.0, 90.0,90.0,90.0,90.0]
        # Позиция на момент начала движения (для интерполяции в moveAuto).
        self.lastPos = [90,90,90,90, 90,90,90,90]
        # Цель на момент старта шага (для обнаружения смены цели "на ходу").
        self.ingGoal = [90,90,90,90, 90,90,90,90]
        # Аппаратные ограничения по каналам (канал 3 и 4 — механические лимиты).
        self.maxPos  = [180,180,180,180, 100,180,180,180]
        self.minPos  = [0,0,0,85, 75,0,0,0]
        # Скорость "качелей" для каждого канала (режим wiggle).
        self.scSpeed = [0,0,0,0, 0,0,0,0]

        self.ctrlRangeMax = 180
        self.ctrlRangeMin = 0
        self.angleRange = 180

        '''
        scMode: 'init' 'auto' 'certain' 'quick' 'wiggle'
        '''
        self.scMode = 'auto'
        # Время полного хода в режиме 'auto' (сек).
        self.scTime = 2.0
        # Количество шагов интерполяции в режиме 'auto'.
        self.scSteps = 30
        # Пауза между шагами в режиме 'certain' (сек).
        self.scDelay = 0.09
        # Время, уже потраченное на запись в PCA9685 (вычитается из паузы).
        self.scMoveTime = 0.09
        
        self.goalUpdate = 0
        self.wiggleID = 0
        self.wiggleDirection = 1

        super(ServoCtrl, self).__init__(*args, **kwargs)
        self.__flag = threading.Event()
        self.__flag.clear()

    def set_angle(self,ID, angle):
        """Немедленно выставляет угол сервоприводу (без плавности).

        Вход:
          ID    — номер канала PCA9685 (0..7).
          angle — угол в градусах (0..180; ограничения min/maxPos НЕ проверяются).
        Выход: нет.

        ВНИМАНИЕ (точка для оптимизации): объект servo.Servo создаётся заново
        на каждый вызов. При частых вызовах (moveAuto/moveCert/moveWiggle)
        это лишние аллокации. Лучше создать Servo-объекты один раз в __init__.
        """
        servo_angle = servo.Servo(self.pwm_servo.channels[ID], min_pulse=500, max_pulse=2400,actuation_range=180)
        servo_angle.angle = angle

    def pause(self):
        """Усыпляет поток: он будет ждать в run() до вызова resume()."""
        print('......................pause..........................')
        self.__flag.clear()

    def resume(self):
        """Будит поток: run() начнёт выполнять scMove()."""
        print('resume')
        self.__flag.set()

    def moveInit(self):
        """Переводит ВСЕ 8 сервоприводов в их стартовые позиции initPos
        и усыпляет поток.

        Вход:  нет.
        Выход: нет.
        """
        self.scMode = 'init'
        for i in range(0,servo_num):
            self.set_angle(i,self.initPos[i])
            self.lastPos[i] = self.initPos[i]
            self.nowPos[i] = self.initPos[i]
            self.bufferPos[i] = float(self.initPos[i])
            self.goalPos[i] = self.initPos[i]
        self.pause()

    def initConfig(self, ID, initInput, moveTo):
        """Изменяет стартовую позицию сервопривода (калибровка).

        Вход:
          ID        — канал 0..7.
          initInput — новое значение стартовой позиции (в пределах minPos..maxPos).
          moveTo    — 1/True: сразу повернуть серво в это положение;
                      0/False: только запомнить значение.
        Выход: нет. При выходе за пределы печатает 'initPos Value Error.'
        """
        if initInput > self.minPos[ID] and initInput < self.maxPos[ID]:
            self.initPos[ID] = initInput
            if moveTo:
                self.set_angle(ID,self.initPos[ID])
        else:
            print('initPos Value Error.')

    def moveServoInit(self, ID):
        """Возвращает указанные сервоприводы в их initPos.

        Вход:
          ID — список каналов, например [0,1,2,3,4].
        Выход: нет.

        ВНИМАНИЕ: если передать одиночное число (int), len(ID) вызовет
        TypeError. В WebServer.py в обработчике 'home' передаётся именно
        число (H1_sc.moveServoInit(0)) — это потенциальная ошибка; в
        GUIServer.py правильно передаётся список ([0]).
        """
        self.scMode = 'init'
        for i in range(0,len(ID)):
            self.set_angle(ID[i], self.initPos[ID[i]])
            self.lastPos[ID[i]] = self.initPos[ID[i]]
            self.nowPos[ID[i]] = self.initPos[ID[i]]
            self.bufferPos[ID[i]] = float(self.initPos[ID[i]])
            self.goalPos[ID[i]] = self.initPos[ID[i]]
        self.pause()

    def posUpdate(self):
        """Синхронизирует lastPos с nowPos (запоминает, откуда начинать
        следующую интерполяцию). Использует goalUpdate как "замок", чтобы
        во время копирования не пришла новая цель.

        Вход/выход: нет.
        """
        self.goalUpdate = 1
        for i in range(0,servo_num):
            self.lastPos[i] = self.nowPos[i]
        self.goalUpdate = 0

    def speedUpdate(self, IDinput, speedInput):
        """Задаёт скорости для набора каналов (используется в режиме 'certain').

        Вход:
          IDinput    — список каналов, например [0,1].
          speedInput — список скоростей той же длины.
        Выход: нет.
        """
        for i in range(0,len(IDinput)):
            self.scSpeed[IDinput[i]] = speedInput[i]

    def moveAuto(self):
        """Режим 'auto': плавно ведёт ВСЕ сервоприводы к goalPos
        за время scTime, разбивая путь на scSteps шагов.

        Вход:  нет (использует goalPos, lastPos, scTime, scSteps).
        Выход:
          1 — цель изменилась во время движения (прервались, чтобы
              пересчитать траекторию с новой целью);
          0 — все сервоприводы дошли до цели (поток усыплён).

        Формула на каждом шаге i:
          nowPos = lastPos + (goalPos - lastPos)/scSteps * (i+1)
        """
        for i in range(0,servo_num):
            self.ingGoal[i] = self.goalPos[i]

        for i in range(0, self.scSteps):
            for dc in range(0,servo_num):
                if not self.goalUpdate:
                    self.nowPos[dc] = int(round((self.lastPos[dc] + (((self.goalPos[dc] - self.lastPos[dc])/self.scSteps)*(i+1))),0))
                    self.set_angle(dc, self.nowPos[dc])

                if self.ingGoal != self.goalPos:
                    self.posUpdate()
                    time.sleep(self.scTime/self.scSteps)
                    return 1
            time.sleep((self.scTime/self.scSteps - self.scMoveTime))

        self.posUpdate()
        self.pause()
        return 0


    def moveCert(self):
        """Режим 'certain': ведёт сервоприводы к goalPos с заданной скоростью
        (scSpeed), пока nowPos не сравняется с goalPos.

        Вход:  нет (использует goalPos, scSpeed, scDelay).
        Выход:
          1 — цель изменилась "на ходу" (перезапуск с новой целью);
          0 — цель достигнута (поток усыплён).

        Приращение за такт: pwmGenOut(scSpeed)/(1/scDelay).
        """
        for i in range(0,servo_num):
            self.ingGoal[i] = self.goalPos[i]
            self.bufferPos[i] = self.lastPos[i]

        while self.nowPos != self.goalPos:
            for i in range(0,servo_num):
                if self.lastPos[i] < self.goalPos[i]:
                    self.bufferPos[i] += self.pwmGenOut(self.scSpeed[i])/(1/self.scDelay)
                    newNow = int(round(self.bufferPos[i], 0))
                    if newNow > self.goalPos[i]:newNow = self.goalPos[i]
                    self.nowPos[i] = newNow
                elif self.lastPos[i] > self.goalPos[i]:
                    self.bufferPos[i] -= self.pwmGenOut(self.scSpeed[i])/(1/self.scDelay)
                    newNow = int(round(self.bufferPos[i], 0))
                    if newNow < self.goalPos[i]:newNow = self.goalPos[i]
                    self.nowPos[i] = newNow

                if not self.goalUpdate:
                    self.set_angle(i, self.nowPos[i])

                if self.ingGoal != self.goalPos:
                    self.posUpdate()
                    return 1
            self.posUpdate()
            time.sleep(self.scDelay-self.scMoveTime)

        else:
            self.pause()
            return 0


    def pwmGenOut(self, angleInput):
        """Пересчитывает "скорость" (или угол) в величину приращения
        с учётом диапазона управления.

        Вход:  angleInput — число (скорость/угол).
        Выход: int — (ctrlRangeMax-ctrlRangeMin)/angleRange * angleInput
               (при настройках по умолчанию 1:1, т.е. просто округление).
        """
        return int(round(((self.ctrlRangeMax-self.ctrlRangeMin)/self.angleRange*angleInput),0))


    def setAutoTime(self, autoSpeedSet):
        """Задаёт время полного хода для режима 'auto'.

        Вход: autoSpeedSet — секунды (например 1.5 = быстрее, 3.0 = плавнее).
        Выход: нет.
        """
        self.scTime = autoSpeedSet


    def setDelay(self, delaySet):
        """Задаёт паузу между тактами режима 'certain'.

        Вход: delaySet — секунды.  Выход: нет.
        """
        self.scDelay = delaySet


    def autoSpeed(self, ID, angleInput):
        """Плавно (режим 'auto') отводит сервоприводы на заданный угол
        ОТНОСИТЕЛЬНО initPos.

        Вход:
          ID         — список каналов, например [2] (pan) или [4] (tilt).
          angleInput — список приращений угла в градусах (может быть
                       отрицательным). Например [-20] — на 20° "влево".
        Выход: нет. Поток просыпается и начинает движение.

        Новая цель = initPos[ID] + pwmGenOut(угол)*sc_direction[ID],
        ограниченная minPos/maxPos.
        """
        self.scMode = 'auto'
        self.goalUpdate = 1
        for i in range(0,len(ID)):
            newGoal = self.initPos[ID[i]] + self.pwmGenOut(angleInput[i])*self.sc_direction[ID[i]]
            if newGoal>self.maxPos[ID[i]]:newGoal=self.maxPos[ID[i]]
            elif newGoal<self.minPos[ID[i]]:newGoal=self.minPos[ID[i]]
            self.goalPos[ID[i]] = newGoal
        self.goalUpdate = 0
        self.resume()


    def certSpeed(self, ID, angleInput, speedSet):
        """То же, что autoSpeed(), но с заданной скоростью (режим 'certain').

        Вход:
          ID         — список каналов.
          angleInput — список приращений угла от initPos.
          speedSet   — список скоростей (по одному значению на канал).
        Выход: нет.
        """
        self.scMode = 'certain'
        self.goalUpdate = 1
        for i in range(0,len(ID)):
            newGoal = self.initPos[ID[i]] + self.pwmGenOut(angleInput[i])*self.sc_direction[ID[i]]
            if newGoal>self.maxPos[ID[i]]:newGoal=self.maxPos[ID[i]]
            elif newGoal<self.minPos[ID[i]]:newGoal=self.minPos[ID[i]]
            self.goalPos[ID[i]] = newGoal
        self.speedUpdate(ID, speedSet)
        self.goalUpdate = 0
        self.resume()


    def moveWiggle(self):
        """Режим 'wiggle': сдвигает ОДИН сервопривод (wiggleID) на один шаг
        в направлении wiggleDirection. Вызывается потоком в цикле, пока
        не будет достигнут предел — тогда автоматически stopWiggle().

        Вход:  нет (использует wiggleID, wiggleDirection, scSpeed, scDelay).
        Выход: нет.
        Именно этот режим обеспечивает "непрерывное" вращение, пока
        пользователь держит кнопку (singleServo + stopWiggle).
        """
        self.bufferPos[self.wiggleID] += self.wiggleDirection*self.sc_direction[self.wiggleID]*self.pwmGenOut(self.scSpeed[self.wiggleID])/(1/self.scDelay)
        newNow = int(round(self.bufferPos[self.wiggleID], 0))
        if self.bufferPos[self.wiggleID] > self.maxPos[self.wiggleID]:self.bufferPos[self.wiggleID] = self.maxPos[self.wiggleID]
        elif self.bufferPos[self.wiggleID] < self.minPos[self.wiggleID]:self.bufferPos[self.wiggleID] = self.minPos[self.wiggleID]
        self.nowPos[self.wiggleID] = newNow
        self.lastPos[self.wiggleID] = newNow
        if self.bufferPos[self.wiggleID] < self.maxPos[self.wiggleID] and self.bufferPos[self.wiggleID] > self.minPos[self.wiggleID]:
            self.set_angle(self.wiggleID, self.nowPos[self.wiggleID])
        else:
            self.stopWiggle()
        time.sleep(self.scDelay-self.scMoveTime)


    def stopWiggle(self):
        """Останавливает режим 'wiggle' (усыпляет поток и фиксирует позицию).

        Вход/выход: нет.
        """
        self.pause()
        self.posUpdate()


    def singleServo(self, ID, direcInput, speedSet):
        """Запускает непрерывное вращение одного сервопривода ("качели").

        Вход:
          ID         — канал 0..7.
          direcInput — направление: 1 или -1 (прибавлять/убавлять угол).
          speedSet   — скорость (шаг за такт, обычно 1..20; в серверах
                       используется 1 для камеры и 2 для манипулятора).
        Выход: нет. Поток просыпается и крутит серво до stopWiggle()
        или до достижения аппаратного предела.

        ИСПОЛЬЗУЕТСЯ: кнопки armUp/armDown, handUp/handDown, lookleft/lookright,
        grab/loose, up/down в WebServer/APPServer/GUIServer.
        """
        self.wiggleID = ID
        self.wiggleDirection = direcInput
        self.scSpeed[ID] = speedSet
        self.scMode = 'wiggle'
        self.posUpdate()
        self.resume()


    def moveAngle(self, ID, angleInput):
        """Немедленно (без плавности) поворачивает сервопривод на угол
        ОТНОСИТЕЛЬНО initPos с учётом ограничений.

        Вход:
          ID         — канал 0..7.
          angleInput — приращение угла от initPos (например -50 или 50).
        Выход: нет.

        ИСПОЛЬЗУЕТСЯ: в camera_opencv.servoMove() для слежения камерой,
        а также в GUI/FPV-режимах для установки в 0.
        """
        # print(angleInput)
        self.nowPos[ID] = int(self.initPos[ID] + self.sc_direction[ID]*self.pwmGenOut(angleInput))
        # print(self.nowPos[ID])
        if self.nowPos[ID] > self.maxPos[ID]:self.nowPos[ID] = self.maxPos[ID]
        elif self.nowPos[ID] < self.minPos[ID]:self.nowPos[ID] = self.minPos[ID]
        self.lastPos[ID] = self.nowPos[ID]
        # print(self.nowPos[ID])
        self.set_angle(ID, self.nowPos[ID])


    def scMove(self):
        """Диспетчер: выбирает обработчик по текущему scMode.
        Вызывается из run() каждый раз после resume().
        """
        if self.scMode == 'init':
            self.moveInit()
        elif self.scMode == 'auto':
            self.moveAuto()
        elif self.scMode == 'certain':
            self.moveCert()
        elif self.scMode == 'wiggle':
            self.moveWiggle()


    def setPWM(self, ID, PWM_input):
        """Жёстко выставляет позицию сервопривода и синхронизирует все
        внутренние массивы (используется при калибровке из веб-интерфейса).

        Вход:
          ID        — канал 0..7.
          PWM_input — целевой угол (0..180).
        Выход: нет. Поток усыпляется.
        """
        self.lastPos[ID] = PWM_input
        self.nowPos[ID] = PWM_input
        self.bufferPos[ID] = float(PWM_input)
        self.goalPos[ID] = PWM_input
        self.set_angle(ID, PWM_input)
        self.pause()


    def run(self):
        """Тело потока: ждёт resume(), выполняет scMove(), повторяет.
        Именно благодаря этому сервоприводы двигаются параллельно
        с обработкой команд сервера.
        """
        while 1:
            self.__flag.wait()
            self.scMove()
            pass


if __name__ == '__main__':
    # Самопроверка: качаем канал 1 (H2/hand) в диапазоне ±50° от initPos.
    scGear = ServoCtrl()
    scGear.moveInit()
    scGear.start()
    
    value = 0
    dir = 1
    while 1:
        scGear.moveAngle(1, -50)
        time.sleep(1)
        # sc.singleServo(0, -1, 10)
        scGear.moveAngle(1, 50)
        time.sleep(1)

