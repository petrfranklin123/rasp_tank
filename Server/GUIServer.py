#!/usr/bin/env/python
# File name   : GUIServer.py
# Website     : www.Adeept.com
# Author      : Adeept
# Date		  : 2025/04/18
"""
===============================================================================
МОДУЛЬ GUIServer.py — сервер для ПК-клиента с GUI (Client/GUI.py)
===============================================================================
НАЗНАЧЕНИЕ:
    Режим работы "ПК управляет роботом по TCP". Сервер:
      1) слушает TCP-порт 10223, принимает ОДНОГО клиента (GUI.py);
      2) поднимает FPV-поток по ZeroMQ (FPV.py) на IP клиента:5555;
      3) обрабатывает текстовые команды из GUI и отвечает JSON-строками.

ПРОТОКОЛ:
    TCP 10223, обмен текстом (UTF-8).
    Клиент -> робот: строки команд ('forward', 'left', 'findColor', ...).
    Робот -> клиент: JSON {"status","title","data"} + служебные строки
    ('FindColor', 'WatchDog', 'CVFL_on', 'Switch_1_on', ...), по которым
    GUI перекрашивает кнопки.

    Команды те же, что в WebServer, плюс:
      CVFL / CVFLColorSet / CVFLL1 / CVFLL2 / CVFLSP — настройки линии;
      findColorSet {'title':'findColorSet','data':[r,g,b]} — цвет объекта;
      get_info — телеметрия.

ОТЛИЧИЯ ОТ WebServer/APPServer:
    * нет WebSocket и Flask — видео идёт через ZeroMQ напрямую в GUI;
    * все сервоприводы управляются ОДНИМ объектом scGear (общая очередь
      команд) — команды манипулятора и камеры обрабатываются последовательно;
    * сервоприводы сбрасываются в 0 через moveAngle, а не singleServo.

ЗАВИСИМОСТИ: FPV.py (видео), functions.py (автономные режимы), Voltage.py.
===============================================================================
"""

import time
import threading
import move
import os
import info
import RPIservo

import functions
import robotLight
import switch
import socket
import ast
import FPV
import json
import Voltage
import subprocess

speed_set = 25       # скорость движения по умолчанию (%)

# --- OLED (необязательный) ---
OLED_connection = 1
try:
    import OLED
    screen = OLED.OLED_ctrl()
    screen.start()
    screen.screen_show(1, 'ADEEPT.COM')
except:
    OLED_connection = 0
    print('OLED disconnected\n')
    pass

# Единый объект сервоприводов (поток запущен) — все 5 серво через него
scGear = RPIservo.ServoCtrl()
scGear.moveInit()
scGear.start()
batteryMonitor = Voltage.BatteryLevelMonitor()
batteryMonitor.start()


init_pwm = []
for i in range(8):
    init_pwm.append(scGear.initPos[i])
init_pwm0 = scGear.initPos[0]
init_pwm1 = scGear.initPos[1]
init_pwm2 = scGear.initPos[2]
init_pwm3 = scGear.initPos[3]
init_pwm4 = scGear.initPos[4]

# Автономные режимы
fuc = functions.Functions()
fuc.setup()
fuc.start()

curpath = os.path.realpath(__file__)
thisPath = "/" + os.path.dirname(curpath)

def servoPosInit():
    """Возвращает сервоприводы 0..4 в стартовые позиции (init_pwm).

    Вход/выход: нет.
    """
    scGear.initConfig(0,init_pwm[0],1)
    scGear.initConfig(1,init_pwm[1],1)
    scGear.initConfig(2,init_pwm[2],1)
    scGear.initConfig(3,init_pwm[3],1)
    scGear.initConfig(4,init_pwm[4],1)


def FPV_thread():
    """Целевая функция потока видео: создаёт FPV и запускает отправку кадров
    на IP подключившегося клиента (addr[0]).

    Вход/выход: нет.
    Вызывается в отдельном потоке после accept().
    """
    global fpv
    fpv=FPV.FPV()
    fpv.capture_thread(addr[0])

def functionSelect(command_input, response):
    """Обрабатывает команды включения/выключения режимов.

    Вход: command_input — строка команды; response — словарь ответа.
    Выход: нет.

    Отличия от WebServer:
      * findColor/motionGet/stopCV управляют FPV (FindColor/WatchDog/FindLineMode);
      * на клиент отправляются служебные строки ('FindColor', 'WatchDog',
        'CVFL_on') для подсветки кнопок в GUI.
    """
    if 'findColor' == command_input:
        if OLED_connection:
            screen.screen_show(4,'FindColor')
        fpv.FindColor(1)
        tcpCliSock.send(('FindColor').encode())

    elif 'motionGet' == command_input:
        if OLED_connection:
            screen.screen_show(4,'MotionGet')
        fpv.WatchDog(1)
        tcpCliSock.send(('WatchDog').encode())

    elif 'stopCV' == command_input:
        if OLED_connection:
            screen.screen_show(4,'FUNCTION OFF')
        fpv.FindColor(0)
        fpv.WatchDog(0)
        FPV.FindLineMode = 0
        time.sleep(0.5)
        move.motorStop()
        switch.switch(1,0)
        switch.switch(2,0)
        switch.switch(3,0)

    elif 'police' == command_input:
        if OLED_connection:
            screen.screen_show(4,'POLICE')
        ws2812.police()

    elif 'policeOff' == command_input:
        if OLED_connection:
            screen.screen_show(4,'FUNCTION OFF')
        ws2812.breath(70,70,255)

    elif 'automatic' == command_input:
        if OLED_connection:
            screen.screen_show(4,'Automatic')
        fuc.automatic()

    elif 'automaticOff' == command_input:
        if OLED_connection:
            screen.screen_show(4,'FUNCTION OFF')
        fuc.pause()

    elif 'trackLine' == command_input:
        if OLED_connection:
            screen.screen_show(4,'TrackLine')
        servoPosInit()
        fuc.trackLine()

    elif 'trackLineOff' == command_input:
        if OLED_connection:
            screen.screen_show(4,'FUNCTION OFF')
        fuc.pause()


def switchCtrl(command_input):
    """Обрабатывает команды портов 1..3.

    Вход: command_input — строка команды.
    Выход: нет.
    """
    if 'Switch_1_on' in command_input:
        switch.switch(1,1)

    elif 'Switch_1_off' in command_input:
        switch.switch(1,0)

    elif 'Switch_2_on' in command_input:
        switch.switch(2,1)

    elif 'Switch_2_off' in command_input:
        switch.switch(2,0)

    elif 'Switch_3_on' in command_input:
        switch.switch(3,1)

    elif 'Switch_3_off' in command_input:
        switch.switch(3,0) 


def robotCtrl(command_input):
    """Обрабатывает движение шасси и сервоприводы (режим ПК-GUI).

    Вход: command_input — строка команды.
    Выход: нет.

    ВНИМАНИЕ (в отличие от WebServer):
      * все сервоприводы управляются ОДНИМ scGear — если одновременно
        крутить камеру и клешню, вторая команда заменит первую
        (singleServo хранит только один wiggleID);
      * lookleft/lookright имеют ИНВЕРТИРОВАННЫЕ знаки (1/-1) по сравнению
        с WebServer — при унификации поведения это нужно учесть;
      * 'backward' вызывает move(speed, 1, "mid"), в WebServer — "no".
    """
    if 'forward' == command_input:
        move.move(speed_set, -1, "mid")
    
    elif 'backward' == command_input:
        move.move(speed_set, 1, "mid")

    elif 'DS' in command_input:
        move.motorStop()

    elif 'left' == command_input:
        move.move(speed_set, 1, "left")

    elif 'right' == command_input:
        move.move(speed_set, 1, "right")

    elif 'TS' in command_input:
        move.motorStop()

    elif 'armUp' == command_input:
        scGear.singleServo(0, -1, 2)

    elif 'armDown' == command_input:
        scGear.singleServo(0,  1, 2)

    elif 'armStop' in command_input:
        scGear.stopWiggle()

    elif 'handUp' == command_input:
        scGear.singleServo(1, 1, 2)

    elif 'handDown' == command_input:
        scGear.singleServo(1, -1, 2)

    elif 'handStop' in command_input:
        scGear.stopWiggle()

    elif 'lookleft' == command_input:
        scGear.singleServo(2,  1, 2)

    elif 'lookright' == command_input:
        scGear.singleServo(2, -1, 2)

    elif 'LRstop' in command_input:
        scGear.stopWiggle()

    elif 'grab' == command_input:
        scGear.singleServo(3, -1, 2)

    elif 'loose' == command_input:
        scGear.singleServo(3,  1, 2)

    elif 'GLstop' in command_input:
        scGear.stopWiggle()

    elif 'up' == command_input: # camera
        scGear.singleServo(4, -1, 1)
    elif 'down' == command_input:
        scGear.singleServo(4,1, 1)
    elif 'UDstop' in command_input:
        scGear.stopWiggle()


    elif 'home' == command_input:
        scGear.moveServoInit([0])
        scGear.moveServoInit([1])
        scGear.moveServoInit([2])
        scGear.moveServoInit([3])
        scGear.moveServoInit([4])


def configPWM(command_input):
    """Калибровка сервоприводов из GUI.

    Вход: command_input — строка команды.
    Выход: нет.

    Команды:
      SiLeft <n>  — init_pwmN -= 1 и сразу setPWM;
      SiRight <n> — init_pwmN += 1 и сразу setPWM;
      PWMMS <n>   — повернуть серво n в положение 0 (moveAngle(n,0));
      PWMINIT     — вернуть все серво в initPos;
      PWMD        — сбросить init_pwm0..4 в 90 и повернуть серво в 0.

    ОТЛИЧИЕ ОТ WebServer: калибровка НЕ сохраняется в RPIservo.py
    (нет replace_num) — значения действуют только до перезапуска.
    """
    global init_pwm0, init_pwm1, init_pwm2, init_pwm3, init_pwm4

    if 'SiLeft' in command_input:
        numServo = int(command_input[7:])
        if numServo == 0:
            init_pwm0 -= 1
            scGear.setPWM(0,init_pwm0)
        elif numServo == 1:
            init_pwm1 -= 1
            scGear.setPWM(1,init_pwm1)
        elif numServo == 2:
            init_pwm2 -= 1
            scGear.setPWM(2,init_pwm2)
        elif numServo == 3:
            init_pwm3 -= 1
            scGear.setPWM(3,init_pwm3)
        elif numServo == 4:
            init_pwm4 -= 1
            scGear.setPWM(4,init_pwm4)

    if 'SiRight' in command_input:
        numServo = int(command_input[8:])
        if numServo == 0:
            init_pwm0 += 1
            scGear.setPWM(0,init_pwm0)
        elif numServo == 1:
            init_pwm1 += 1
            scGear.setPWM(1,init_pwm1)
        elif numServo == 2:
            init_pwm2 += 1
            scGear.setPWM(2,init_pwm2)
        elif numServo == 3:
            init_pwm3 += 1
            scGear.setPWM(3,init_pwm3)
        elif numServo == 4:
            init_pwm4 += 1
            scGear.setPWM(4,init_pwm4)

    if 'PWMMS' in command_input:
        numServo = int(command_input[6:])
        scGear.moveAngle(numServo, 0)

    if 'PWMINIT' == command_input:
        servoPosInit()
    elif 'PWMD' in command_input:
        init_pwm0 = 90 
        init_pwm1 = 90 
        init_pwm2 = 90 
        init_pwm3 = 90 
        init_pwm4 = 90
        for i in range(5):
            scGear.moveAngle(i, 0)


def recv_msg(tcpCliSock):
    """Главный цикл приёма команд по TCP.

    Вход:
      tcpCliSock — принятое соединение (socket).
    Выход: нет (цикл до разрыва соединения).

    Шаги:
      1) recv(BUFSIZ) -> decode;
      2) передать в robotCtrl / switchCtrl / functionSelect / configPWM;
      3) обработать get_info, wsB, CVFL*, findColorSet;
      4) отправить JSON-ответ (sendall).

    ВНИМАНИЕ (найденные ошибки):
      * в ветке CVFLSP используется set_lip1 (переменная из CVFLL1) —
        при вводе CVFLSP без предварительного CVFLL1 будет NameError,
        который глушится except.
      * ответ отправляется целиком (sendall), а служебные строки
        (FindColor, WatchDog, CVFL_on) — через send; GUI читает поток
        частями и распознаёт по подстрокам.
    """
    global speed_set
    move.setup()

    while True: 
        response = {
            'status' : 'ok',
            'title' : '',
            'data' : None
        }
        data = tcpCliSock.recv(BUFSIZ).decode()
        print(data)

        if not data:
            continue
        if isinstance(data,str):
            robotCtrl(data)
            switchCtrl(data)
            functionSelect(data, response)
            configPWM(data)

            if 'get_info' == data:
                response['title'] = 'get_info'
                response['data'] = [info.get_cpu_tempfunc(), info.get_cpu_use(), info.get_ram_info()]
            if 'wsB' in data:
                try:
                    set_B=data.split()
                    speed_set = int(set_B[1])
                except:
                    pass
            elif 'CVFL' == data:
                FPV.FindLineMode = 1
                tcpCliSock.send(('CVFL_on').encode())


            elif 'CVFLColorSet' in data:
                color = int(data.split()[1])
                FPV.lineColorSet = color

            elif 'CVFLL1' in data:
                try:
                    set_lip1=data.split()
                    lip1_set = int(set_lip1[1])
                    FPV.linePos_1 = lip1_set
                except:
                    pass

            elif 'CVFLL2' in data:
                try:
                    set_lip2=data.split()
                    lip2_set = int(set_lip2[1])
                    FPV.linePos_2 = lip2_set
                except:
                    pass

            elif 'CVFLSP' in data:
                try:
                    set_err=data.split()
                    err_set = int(set_lip1[1])
                    FPV.findLineError = err_set
                except:
                    pass

            elif 'findColorSet' in data:
                try:
                    command_dict = ast.literal_eval(data)
                    if 'data' in command_dict and len(command_dict['data']) == 3:
                        r, g, b = command_dict['data']
                        fpv.colorFindSet(b, g, r)
                        print(f"color: r={r}, g={g}, b={b}")
                except (SyntaxError, ValueError):
                    print("The received string format is incorrect and cannot be parsed.")
        else:
            pass
        response = json.dumps(response)
        tcpCliSock.sendall(response.encode())

def show_wlan0_ip():
    """Показывает IP wlan0 на OLED (строка 2). Вход/выход: нет."""
    try:
        if OLED_connection:
            result = subprocess.run(
                "ifconfig wlan0 | grep 'inet ' | awk '{print $2}'",
                shell=True,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                encoding='utf-8'
            ) 
            screen.screen_show(2, "IP:" + result.stdout.strip())
    except Exception as e:
        pass

def show_network_mode():
    """Показывает режим сети на OLED (строка 3). Вход/выход: нет."""
    try:
        if OLED_connection:
            result = subprocess.run(
                "if iw dev wlan0 link | grep -q 'Connected'; then echo 'Station Mode'; else echo 'AP Mode'; fi",
                shell=True,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                encoding='utf-8'
            )
            screen.screen_show(3, result.stdout.strip())
    except Exception as e:
        pass


if __name__ == '__main__':
    # 1) порты выключены;
    switch.switchSetup()
    switch.set_all_switch_off()       

    # 2) информация о сети на OLED;
    show_wlan0_ip()
    time.sleep(0.5)
    show_network_mode()                           

    # 3) LED-лента — "дыхание" синим;
    ws2812=robotLight.Adeept_SPI_LedPixel(16, 255)
    try:
        if ws2812.check_spi_state() != 0:
            ws2812.start()
            ws2812.breath(70,70,255)                       # Set the brightness of lights.
    except:
        ws2812.led_close()
        pass

    # 4) TCP-сервер: ждём ОДНОГО клиента (GUI.py);
    HOST = ''
    PORT = 10223                              #Define port serial 
    BUFSIZ = 1024                             #Define buffer size
    ADDR = (HOST, PORT)

    try:                  #Start server,waiting for client
        tcpSerSock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        tcpSerSock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        tcpSerSock.bind(ADDR)
        tcpSerSock.listen(5)                   
        print("Waiting for client connection")
        tcpCliSock, addr = tcpSerSock.accept()
        print("Connected to the client :" + str(addr))
        # 5) поток видео (ZeroMQ) на IP клиента;
        fps_threading=threading.Thread(target=FPV_thread)         #Define a thread for FPV and OpenCV
        fps_threading.setDaemon(True)                             #'True' means it is a front thread,it would close when the mainloop() closes
        fps_threading.start()   
        # 6) основной цикл команд;
        recv_msg(tcpCliSock)  
    except Exception as e:
        print(e)
        ws2812.set_all_led_color_data(0,0,0)
        ws2812.show()

    # 7) при выходе гасим ленту.
    try:
        ws2812.set_all_led_color_data(0,0,0)
        ws2812.show()
    except:
        pass

scGear = RPIservo.ServoCtrl()
scGear.moveInit()
scGear.start()
batteryMonitor = Voltage.BatteryLevelMonitor()
batteryMonitor.start()


init_pwm = []
for i in range(8):
    init_pwm.append(scGear.initPos[i])
init_pwm0 = scGear.initPos[0]
init_pwm1 = scGear.initPos[1]
init_pwm2 = scGear.initPos[2]
init_pwm3 = scGear.initPos[3]
init_pwm4 = scGear.initPos[4]

fuc = functions.Functions()
fuc.setup()
fuc.start()

curpath = os.path.realpath(__file__)
thisPath = "/" + os.path.dirname(curpath)

def servoPosInit():
    scGear.initConfig(0,init_pwm[0],1)
    scGear.initConfig(1,init_pwm[1],1)
    scGear.initConfig(2,init_pwm[2],1)
    scGear.initConfig(3,init_pwm[3],1)
    scGear.initConfig(4,init_pwm[4],1)


def FPV_thread():
    global fpv
    fpv=FPV.FPV()
    fpv.capture_thread(addr[0])

def functionSelect(command_input, response):
    if 'findColor' == command_input:
        if OLED_connection:
            screen.screen_show(4,'FindColor')
        fpv.FindColor(1)
        tcpCliSock.send(('FindColor').encode())

    elif 'motionGet' == command_input:
        if OLED_connection:
            screen.screen_show(4,'MotionGet')
        fpv.WatchDog(1)
        tcpCliSock.send(('WatchDog').encode())

    elif 'stopCV' == command_input:
        if OLED_connection:
            screen.screen_show(4,'FUNCTION OFF')
        fpv.FindColor(0)
        fpv.WatchDog(0)
        FPV.FindLineMode = 0
        time.sleep(0.5)
        move.motorStop()
        switch.switch(1,0)
        switch.switch(2,0)
        switch.switch(3,0)

    elif 'police' == command_input:
        if OLED_connection:
            screen.screen_show(4,'POLICE')
        ws2812.police()

    elif 'policeOff' == command_input:
        if OLED_connection:
            screen.screen_show(4,'FUNCTION OFF')
        ws2812.breath(70,70,255)

    elif 'automatic' == command_input:
        if OLED_connection:
            screen.screen_show(4,'Automatic')
        fuc.automatic()

    elif 'automaticOff' == command_input:
        if OLED_connection:
            screen.screen_show(4,'FUNCTION OFF')
        fuc.pause()

    elif 'trackLine' == command_input:
        if OLED_connection:
            screen.screen_show(4,'TrackLine')
        servoPosInit()
        fuc.trackLine()

    elif 'trackLineOff' == command_input:
        if OLED_connection:
            screen.screen_show(4,'FUNCTION OFF')
        fuc.pause()


def switchCtrl(command_input):
    if 'Switch_1_on' in command_input:
        switch.switch(1,1)

    elif 'Switch_1_off' in command_input:
        switch.switch(1,0)

    elif 'Switch_2_on' in command_input:
        switch.switch(2,1)

    elif 'Switch_2_off' in command_input:
        switch.switch(2,0)

    elif 'Switch_3_on' in command_input:
        switch.switch(3,1)

    elif 'Switch_3_off' in command_input:
        switch.switch(3,0) 


def robotCtrl(command_input):
    if 'forward' == command_input:
        move.move(speed_set, -1, "mid")
    
    elif 'backward' == command_input:
        move.move(speed_set, 1, "mid")

    elif 'DS' in command_input:
        move.motorStop()

    elif 'left' == command_input:
        move.move(speed_set, 1, "left")

    elif 'right' == command_input:
        move.move(speed_set, 1, "right")

    elif 'TS' in command_input:
        move.motorStop()

    elif 'armUp' == command_input:
        scGear.singleServo(0, -1, 2)

    elif 'armDown' == command_input:
        scGear.singleServo(0,  1, 2)

    elif 'armStop' in command_input:
        scGear.stopWiggle()

    elif 'handUp' == command_input:
        scGear.singleServo(1, 1, 2)

    elif 'handDown' == command_input:
        scGear.singleServo(1, -1, 2)

    elif 'handStop' in command_input:
        scGear.stopWiggle()

    elif 'lookleft' == command_input:
        scGear.singleServo(2,  1, 2)

    elif 'lookright' == command_input:
        scGear.singleServo(2, -1, 2)

    elif 'LRstop' in command_input:
        scGear.stopWiggle()

    elif 'grab' == command_input:
        scGear.singleServo(3, -1, 2)

    elif 'loose' == command_input:
        scGear.singleServo(3,  1, 2)

    elif 'GLstop' == command_input:
        scGear.stopWiggle()

    elif 'up' == command_input: # camera
        scGear.singleServo(4, -1, 1)
    elif 'down' == command_input:
        scGear.singleServo(4,1, 1)
    elif 'UDstop' in command_input:
        scGear.stopWiggle()


    elif 'home' == command_input:
        scGear.moveServoInit([0])
        scGear.moveServoInit([1])
        scGear.moveServoInit([2])
        scGear.moveServoInit([3])
        scGear.moveServoInit([4])


def configPWM(command_input):
    global init_pwm0, init_pwm1, init_pwm2, init_pwm3, init_pwm4

    if 'SiLeft' in command_input:
        numServo = int(command_input[7:])
        if numServo == 0:
            init_pwm0 -= 1
            scGear.setPWM(0,init_pwm0)
        elif numServo == 1:
            init_pwm1 -= 1
            scGear.setPWM(1,init_pwm1)
        elif numServo == 2:
            init_pwm2 -= 1
            scGear.setPWM(2,init_pwm2)
        elif numServo == 3:
            init_pwm3 -= 1
            scGear.setPWM(3,init_pwm3)
        elif numServo == 4:
            init_pwm4 -= 1
            scGear.setPWM(4,init_pwm4)

    if 'SiRight' in command_input:
        numServo = int(command_input[8:])
        if numServo == 0:
            init_pwm0 += 1
            scGear.setPWM(0,init_pwm0)
        elif numServo == 1:
            init_pwm1 += 1
            scGear.setPWM(1,init_pwm1)
        elif numServo == 2:
            init_pwm2 += 1
            scGear.setPWM(2,init_pwm2)
        elif numServo == 3:
            init_pwm3 += 1
            scGear.setPWM(3,init_pwm3)
        elif numServo == 4:
            init_pwm4 += 1
            scGear.setPWM(4,init_pwm4)

    if 'PWMMS' in command_input:
        numServo = int(command_input[6:])
        scGear.moveAngle(numServo, 0)

    if 'PWMINIT' == command_input:
        servoPosInit()
    elif 'PWMD' in command_input:
        init_pwm0 = 90 
        init_pwm1 = 90 
        init_pwm2 = 90 
        init_pwm3 = 90 
        init_pwm4 = 90
        for i in range(5):
            scGear.moveAngle(i, 0)


def recv_msg(tcpCliSock):
    global speed_set
    move.setup()

    while True: 
        response = {
            'status' : 'ok',
            'title' : '',
            'data' : None
        }
        data = tcpCliSock.recv(BUFSIZ).decode()
        print(data)

        if not data:
            continue
        if isinstance(data,str):
            robotCtrl(data)
            switchCtrl(data)
            functionSelect(data, response)
            configPWM(data)

            if 'get_info' == data:
                response['title'] = 'get_info'
                response['data'] = [info.get_cpu_tempfunc(), info.get_cpu_use(), info.get_ram_info()]
            if 'wsB' in data:
                try:
                    set_B=data.split()
                    speed_set = int(set_B[1])
                except:
                    pass
            elif 'CVFL' == data:
                FPV.FindLineMode = 1
                tcpCliSock.send(('CVFL_on').encode())


            elif 'CVFLColorSet' in data:
                color = int(data.split()[1])
                FPV.lineColorSet = color

            elif 'CVFLL1' in data:
                try:
                    set_lip1=data.split()
                    lip1_set = int(set_lip1[1])
                    FPV.linePos_1 = lip1_set
                except:
                    pass

            elif 'CVFLL2' in data:
                try:
                    set_lip2=data.split()
                    lip2_set = int(set_lip2[1])
                    FPV.linePos_2 = lip2_set
                except:
                    pass

            elif 'CVFLSP' in data:
                try:
                    set_err=data.split()
                    err_set = int(set_lip1[1])
                    FPV.findLineError = err_set
                except:
                    pass

            elif 'findColorSet' in data:
                try:
                    command_dict = ast.literal_eval(data)
                    if 'data' in command_dict and len(command_dict['data']) == 3:
                        r, g, b = command_dict['data']
                        fpv.colorFindSet(b, g, r)
                        print(f"color: r={r}, g={g}, b={b}")
                except (SyntaxError, ValueError):
                    print("The received string format is incorrect and cannot be parsed.")
        else:
            pass
        response = json.dumps(response)
        tcpCliSock.sendall(response.encode())

def show_wlan0_ip():
    try:
        if OLED_connection:
            result = subprocess.run(
                "ifconfig wlan0 | grep 'inet ' | awk '{print $2}'",
                shell=True,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                encoding='utf-8'
            ) 
            screen.screen_show(2, "IP:" + result.stdout.strip())
    except Exception as e:
        pass

def show_network_mode():
    try:
        if OLED_connection:
            result = subprocess.run(
                "if iw dev wlan0 link | grep -q 'Connected'; then echo 'Station Mode'; else echo 'AP Mode'; fi",
                shell=True,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                encoding='utf-8'
            )
            screen.screen_show(3, result.stdout.strip())
    except Exception as e:
        pass


if __name__ == '__main__':
    switch.switchSetup()
    switch.set_all_switch_off()       

    show_wlan0_ip()
    time.sleep(0.5)
    show_network_mode()                           

    ws2812=robotLight.Adeept_SPI_LedPixel(16, 255)
    try:
        if ws2812.check_spi_state() != 0:
            ws2812.start()
            ws2812.breath(70,70,255)                       # Set the brightness of lights.
    except:
        ws2812.led_close()
        pass

    HOST = ''
    PORT = 10223                              #Define port serial 
    BUFSIZ = 1024                             #Define buffer size
    ADDR = (HOST, PORT)

    try:                  #Start server,waiting for client
        tcpSerSock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        tcpSerSock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        tcpSerSock.bind(ADDR)
        tcpSerSock.listen(5)                   
        print("Waiting for client connection")
        tcpCliSock, addr = tcpSerSock.accept()
        print("Connected to the client :" + str(addr))
        fps_threading=threading.Thread(target=FPV_thread)         #Define a thread for FPV and OpenCV
        fps_threading.setDaemon(True)                             #'True' means it is a front thread,it would close when the mainloop() closes
        fps_threading.start()   
        recv_msg(tcpCliSock)  
    except Exception as e:
        print(e)
        ws2812.set_all_led_color_data(0,0,0)
        ws2812.show()

    try:
        ws2812.set_all_led_color_data(0,0,0)
        ws2812.show()
    except:
        pass

