#!/usr/bin/env/python3
# File name   : server.py
# Production  : RaspTank-Metal
# Website     : www.adeept.com
"""
===============================================================================
МОДУЛЬ WebServer.py — ГЛАВНЫЙ сервер робота для веб-клиента (браузер)
===============================================================================
НАЗНАЧЕНИЕ:
    Точка входа робота. Поднимает:
      1) Flask-сервер (app.py) на порту 5000 — веб-интерфейс + MJPEG-видео;
      2) WebSocket-сервер на порту 8888 — канал команд от браузера;
      3) фоновые потоки: сервоприводы, автономные функции, контроль батареи,
         LED-лента, OLED-экран.

ПРОТОКОЛ КОМАНД (WebSocket, текстовые строки):
    Клиент отправляет текстовую команду, сервер отвечает JSON:
        {"status": "ok", "title": "", "data": null}
    Авторизация: первое сообщение "admin:123456".

    ДВИЖЕНИЕ:  forward / backward / left / right / DS / TS
    СЕРВОПРИВОДЫ: armUp / armDown / armStop
                  handUp / handDown / handStop
                  lookleft / lookright / LRstop
                  grab / loose / GLstop
                  up / down / UDstop        (камера tilt)
                  home                      (все в initPos)
    ПОРТЫ:     Switch_1_on / Switch_1_off ... Switch_3_on / Switch_3_off
    ФУНКЦИИ:   findColor / motionGet / stopCV
               keepDistance / keepDistanceOff
               automatic / automaticOff
               trackLine / trackLineOff
               police / policeOff
    СКОРОСТЬ:  "wsB <0..100>"
    ТЕЛЕМЕТРИЯ:get_info  -> [CPU_temp, CPU_use, RAM_use]
    ЛИНИЯ CV:  CVFL / CVFLColorSet <0|255> / CVFLL1 <y> / CVFLL2 <y> / CVFLSP <err>
    ЦВЕТ:      JSON {"title":"findColorSet","data":[H,S,V]}
    КАЛИБРОВКА: SiLeft <n> / SiRight <n> / PWMMS <n> / PWMINIT / PWMD

СЕРВОПРИВОДЫ (каналы PCA9685):
    0 — H1 плечо, 1 — H2 кисть, 2 — P pan камеры, 3 — G клешня, 4 — T tilt.

ВАЖНО:
    modeSelect ('PT' по умолчанию) определяет, разрешён ли автопилот:
    'automatic' работает только при modeSelect == 'PT'.
===============================================================================
"""

import time
import move
import os
import info
import RPIservo
import functions
import robotLight
import switch
import Voltage
#websocket
import asyncio
import websockets
import json
import app
import subprocess

# --- OLED (необязательный): при отсутствии экрана работаем без него ---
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


functionMode = 0
speed_set = 50        # скорость движения по умолчанию (%)
rad = 0.5
turnWiggle = 60

# Основной поток сервоприводов: инициализирует позиции и НЕ запускается
# (moveInit уже расставил серво; start() не нужен, т.к. используется
#  только для инициализации/калибровки).
scGear = RPIservo.ServoCtrl()
scGear.moveInit()

# Отдельный поток на каждый сервопривод — чтобы движения не блокировали друг друга
P_sc = RPIservo.ServoCtrl()   # pan  (канал 2)
P_sc.start()

T_sc = RPIservo.ServoCtrl()   # tilt (канал 4)
T_sc.start()

H1_sc = RPIservo.ServoCtrl()  # плечо (канал 0)
H1_sc.start()

H2_sc = RPIservo.ServoCtrl()  # кисть (канал 1)
H2_sc.start()

G_sc = RPIservo.ServoCtrl()   # клешня (канал 3)
G_sc.start()


# modeSelect = 'none'
modeSelect = 'PT'             # 'PT' — разрешён автопилот; иначе блокируется

# Стартовые позиции сервоприводов (запоминаются для сброса 'home'/'PWMINIT')
init_pwm0 = scGear.initPos[0]
init_pwm1 = scGear.initPos[1]
init_pwm2 = scGear.initPos[2]
init_pwm3 = scGear.initPos[3]
init_pwm4 = scGear.initPos[4]

# Автономные режимы (Automatic / trackLine / keepDistance)
fuc = functions.Functions()
fuc.setup()
fuc.start()

# Контроль заряда батареи (поток)
batteryMonitor = Voltage.BatteryLevelMonitor()
batteryMonitor.start()

curpath = os.path.realpath(__file__)
thisPath = "/" + os.path.dirname(curpath)

direction_command = 'no'
turn_command = 'no'

def servoPosInit():
    """Возвращает все 5 сервоприводов в стартовые позиции.

    Вход/выход: нет.
    Использует initConfig(ID, initPos, moveTo=1) — сразу поворачивает серво.
    Вызывается при включении режимов, требующих ровной камеры/манипулятора.
    """
    scGear.initConfig(0,init_pwm0,1)
    scGear.initConfig(1,init_pwm1,1)
    scGear.initConfig(2,init_pwm2,1)
    scGear.initConfig(3,init_pwm3,1)
    scGear.initConfig(4,init_pwm4,1)

def replace_num(initial,new_num):   
    """Перезаписывает строку "init_pwmN = ..." в файле RPIservo.py.

    Вход:
      initial — префикс строки, например 'init_pwm0 = ';
      new_num — новое числовое значение.
    Выход: нет.

    ЗАЧЕМ: сохраняет калибровку сервоприводов между перезапусками.
    ВНИМАНИЕ: файл перезаписывается целиком — при сбое питания в момент
    записи RPIservo.py может быть повреждён. Также функция не потокобезопасна.
    """
    global r
    newline=""
    str_num=str(new_num)
    with open(thisPath+"/RPIservo.py","r") as f:
        for line in f.readlines():
            if(line.find(initial) == 0):
                line = initial+"%s" %(str_num+"\n")
            newline += line
    with open(thisPath+"/RPIservo.py","w") as f:
        f.writelines(newline)


def functionSelect(command_input, response):
    """Обрабатывает команды включения/выключения режимов.

    Вход:
      command_input — строка команды от клиента;
      response      — словарь ответа (может дополняться).
    Выход: нет.

    Реализованные команды: findColor, motionGet, stopCV, keepDistance,
    keepDistanceOff, police, policeOff, automatic, automaticOff,
    trackLine, trackLineOff.
    """
    global functionMode
    if 'findColor' == command_input:
        if OLED_connection:
            screen.screen_show(4,'FindColor')
        flask_app.modeselect('findColor')

    if 'motionGet' == command_input:
        if OLED_connection:
            screen.screen_show(4,'MotionGet')
        flask_app.modeselect('watchDog')

    elif 'stopCV' == command_input:
        if OLED_connection:
            screen.screen_show(4,'FUNCTION OFF')
        flask_app.modeselect('none')
        switch.switch(1,0)
        switch.switch(2,0)
        switch.switch(3,0)
        move.motorStop()

    elif 'keepDistance' == command_input:
        if OLED_connection:
            screen.screen_show(4,'KeepDistance')
        servoPosInit()
        fuc.keepDistance()
    elif 'keepDistanceOff' == command_input:
        if OLED_connection:
            screen.screen_show(4,'FUNCTION OFF')
        fuc.pause()
        move.motorStop()
        time.sleep(0.3)
        move.motorStop()

    elif 'police' == command_input:
        if OLED_connection:
            screen.screen_show(4,'POLICE')
        WS2812.police()

    elif 'policeOff' == command_input:
        if OLED_connection:
            screen.screen_show(4,'FUNCTION OFF')
        WS2812.breath(70,70,255)

    elif 'automatic' == command_input:
        if OLED_connection:
            screen.screen_show(4,'Automatic')
        if modeSelect == 'PT':
            fuc.automatic()
        else:
            fuc.pause()

    elif 'automaticOff' == command_input:
        if OLED_connection:
            screen.screen_show(4,'FUNCTION OFF')
        fuc.pause()
        move.motorStop()
        time.sleep(0.3)
        move.motorStop()

    elif 'trackLine' == command_input:
        if OLED_connection:
            screen.screen_show(4,'TrackLine')
        servoPosInit()
        fuc.trackLine()

    elif 'trackLineOff' == command_input:
        if OLED_connection:
            screen.screen_show(4,'FUNCTION OFF')
        fuc.pause()
        move.motorStop()

def switchCtrl(command_input, response):
    """Обрабатывает команды портов 1..3 (Switch_N_on / Switch_N_off).

    Вход: command_input — строка команды; response — словарь ответа.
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

def robotCtrl(command_input, response):
    """Обрабатывает команды движения шасси и сервоприводов.

    Вход:
      command_input — строка команды;
      response      — словарь ответа (не изменяется).
    Выход: нет.

    Запоминает direction_command/turn_command, чтобы корректно останавливать
    шасси: 'DS' останавливает, только если не идёт поворот, и наоборот 'TS'.

    Соответствие сервоприводов:
      armUp/armDown     -> H1_sc, канал 0 (плечо)
      handUp/handDown   -> H2_sc, канал 1 (кисть)
      lookleft/lookright-> P_sc,  канал 2 (pan)
      grab/loose        -> G_sc,  канал 3 (клешня)
      up/down           -> T_sc,  канал 4 (tilt камеры)
      home              -> все в initPos
    """
    global direction_command, turn_command
    if 'forward' == command_input:
        direction_command = 'forward'
        move.move(speed_set, -1, "mid")
    
    elif 'backward' == command_input:
        direction_command = 'backward'
        move.move(speed_set, 1, "no")

    elif 'DS' in command_input:
        direction_command = 'no'
        if turn_command == 'no':
            move.motorStop()

    elif 'left' == command_input:
        turn_command = 'left'
        move.move(speed_set, 1, "left")

    elif 'right' == command_input:
        turn_command = 'right'
        move.move(speed_set, 1, "right")

    elif 'TS' in command_input:
        turn_command = 'no'
        if direction_command == 'no':
            move.motorStop()

    elif 'armUp' == command_input: #servo A
        H1_sc.singleServo(0, -1, 2)
    elif 'armDown' == command_input:
        H1_sc.singleServo(0, 1, 2)
    elif 'armStop' in command_input:
        H1_sc.stopWiggle()

    elif 'handUp' == command_input: # servo B
        H2_sc.singleServo(1, 1, 2)
    elif 'handDown' == command_input:
        H2_sc.singleServo(1, -1, 2)
    elif 'handStop' in command_input:
        H2_sc.stopWiggle()

    elif 'lookleft' == command_input: # servo C
        P_sc.singleServo(2, -1, 2)
    elif 'lookright' == command_input:
        P_sc.singleServo(2, 1, 2)
    elif 'LRstop' in command_input:
        P_sc.stopWiggle()

    elif 'grab' == command_input: # servo D
        G_sc.singleServo(3, -1, 2)
    elif 'loose' == command_input:
        G_sc.singleServo(3, 1, 2)
    elif 'GLstop' in command_input:
        G_sc.stopWiggle()

    elif 'up' == command_input: # camera
        T_sc.singleServo(4, -1, 1)
    elif 'down' == command_input:
        T_sc.singleServo(4,1, 1)
    elif 'UDstop' in command_input:
        T_sc.stopWiggle()

    elif 'home' == command_input:
        H1_sc.moveServoInit(0)
        H2_sc.moveServoInit(1)
        P_sc.moveServoInit(2)
        G_sc.moveServoInit(3)
        T_sc.moveServoInit(4)

def configPWM(command_input, response):
    """Калибровка сервоприводов через веб-интерфейс.

    Вход: command_input — строка команды; response — словарь ответа.
    Выход: нет.

    Команды:
      SiLeft <n>  — уменьшить init_pwmN на 1 (n = 0..4);
      SiRight <n> — увеличить init_pwmN на 1;
      PWMMS <n>   — сохранить текущую позицию как initPos для серво n
                    (перезаписывает RPIservo.py);
      PWMINIT     — вернуть все серво в initPos;
      PWMD        — сбросить все init_pwmN в 90 (по умолчанию).

    ВНИМАНИЕ (найденные ошибки):
      * В блоке 'SiRight' первые три ветки применяют setPWM к "чужим"
        сервоприводам (T_sc для канала 0, P_sc для 1, scGear для 2),
        а затем второй блок if/elif снова увеличивает init_pwm0..2 —
        значение растёт на 2 за одно нажатие, а после 2-й ветки применяется
        уже другое значение. Логика требует переписывания.
      * 'PWMMS' работает только для каналов 0..2 (для 3 и 4 ничего не делает).
    """
    global init_pwm0, init_pwm1, init_pwm2, init_pwm3, init_pwm4
    if 'SiLeft' in command_input:
        numServo = int(command_input[7:])
        if numServo == 0:
            init_pwm0 -= 1
            H1_sc.setPWM(0,init_pwm0)
        elif numServo == 1:
            init_pwm1 -= 1
            H2_sc.setPWM(1,init_pwm1)
        elif numServo == 2:
            init_pwm2 -= 1
            P_sc.setPWM(2,init_pwm2)
        elif numServo == 3:
            init_pwm3 -= 1
            G_sc.setPWM(3,init_pwm3)
        elif numServo == 4:
            init_pwm4 -= 1
            T_sc.setPWM(4,init_pwm4)

    if 'SiRight' in command_input:
        numServo = int(command_input[8:])
        if numServo == 0:
            init_pwm0 += 1
            T_sc.setPWM(0,init_pwm0)
        elif numServo == 1:
            init_pwm1 += 1
            P_sc.setPWM(1,init_pwm1)
        elif numServo == 2:
            init_pwm2 += 1
            scGear.setPWM(2,init_pwm2)

        if numServo == 0:
            init_pwm0 += 1
            H1_sc.setPWM(0,init_pwm0)
        elif numServo == 1:
            init_pwm1 += 1
            H2_sc.setPWM(1,init_pwm1)
        elif numServo == 2:
            init_pwm2 += 1
            P_sc.setPWM(2,init_pwm2)
        elif numServo == 3:
            init_pwm3 += 1
            G_sc.setPWM(3,init_pwm3)
        elif numServo == 4:
            init_pwm4 += 1
            T_sc.setPWM(4,init_pwm4)

    if 'PWMMS' in command_input:
        numServo = int(command_input[6:])
        if numServo == 0:
            T_sc.initConfig(0, init_pwm0, 1)
            replace_num('init_pwm0 = ', init_pwm0)
        elif numServo == 1:
            P_sc.initConfig(1, init_pwm1, 1)
            replace_num('init_pwm1 = ', init_pwm1)
        elif numServo == 2:
            scGear.initConfig(2, init_pwm2, 2)
            replace_num('init_pwm2 = ', init_pwm2)

    if 'PWMINIT' == command_input:
        print(init_pwm1)
        servoPosInit()

    elif 'PWMD' == command_input:
        init_pwm0,init_pwm1,init_pwm2,init_pwm3,init_pwm4=90,90,90,90,90
        T_sc.initConfig(0,90,1)
        replace_num('init_pwm0 = ', 90)

        P_sc.initConfig(1,90,1)
        replace_num('init_pwm1 = ', 90)

        scGear.initConfig(2,90,1)
        replace_num('init_pwm2 = ', 90)

async def check_permit(websocket):
    """Простая авторизация WebSocket-клиента.

    Вход:
      websocket — соединение.
    Выход:
      True — если клиент прислал "admin:123456".
    При неверных данных отправляет отказ и ждёт новую попытку.

    ВНИМАНИЕ: логин/пароль жёстко прописаны в коде — при доработках
    стоит вынести в конфиг.
    """
    while True:
        recv_str = await websocket.recv()
        cred_dict = recv_str.split(":")
        if cred_dict[0] == "admin" and cred_dict[1] == "123456":
            response_str = "congratulation, you have connect with server\r\nnow, you can do something else"
            await websocket.send(response_str)
            return True
        else:
            response_str = "sorry, the username or password is wrong, please submit again"
            await websocket.send(response_str)

async def recv_msg(websocket):
    """Главный цикл приёма команд от веб-клиента.

    Вход:
      websocket — авторизованное соединение.
    Выход: нет (бесконечный цикл, пока клиент подключён).

    Шаги:
      1) принять текст, попытаться распарсить как JSON;
      2) если это строка — передать её в robotCtrl / switchCtrl /
         functionSelect / configPWM, затем обработать спецкоманды;
      3) если это словарь — команды цвета/света;
      4) отправить JSON-ответ клиенту.
    """
    global speed_set, modeSelect

    while True: 
        response = {
            'status' : 'ok',
            'title' : '',
            'data' : None
        }

        data = ''
        data = await websocket.recv()
        try:
            data = json.loads(data)
        except Exception as e:
            print('not A JSON')

        if not data:
            continue

        if isinstance(data,str):
            robotCtrl(data, response)
            switchCtrl(data, response)
            functionSelect(data, response)
            configPWM(data, response)
            if 'get_info' == data:
                response['title'] = 'get_info'
                response['data'] = [info.get_cpu_tempfunc(), info.get_cpu_use(), info.get_ram_info()]
                if OLED_connection:
                    vol = batteryMonitor.get_battery_percentage()
                    screen.screen_show(5,f'bat level:{vol}%')

            if 'wsB' in data:
                try:
                    set_B=data.split()
                    speed_set = int(set_B[1])
                except:
                    pass

            #CVFL
            elif 'CVFL' == data:
                flask_app.modeselect('findlineCV')

            elif 'CVFLColorSet' in data:
                color = int(data.split()[1])
                flask_app.camera.colorSet(color)

            elif 'CVFLL1' in data:
                pos = int(data.split()[1])
                flask_app.camera.linePosSet_1(pos)

            elif 'CVFLL2' in data:
                pos = int(data.split()[1])
                flask_app.camera.linePosSet_2(pos)

            elif 'CVFLSP' in data:
                err = int(data.split()[1])
                flask_app.camera.errorSet(err)

        elif(isinstance(data,dict)):
            if data['title'] == "findColorSet":
                color = data['data']
                flask_app.colorFindSet(color[0],color[1],color[2])

        print(data)
        response = json.dumps(response)
        await websocket.send(response)

async def main_logic(websocket, path):
    """Обработчик одного WebSocket-подключения: авторизация, затем команды."""
    await check_permit(websocket)
    await recv_msg(websocket)


def show_wlan0_ip():
    """Показывает IP-адрес wlan0 на OLED (строка 2).

    Вход/выход: нет. Ошибки молча игнорируются (например, нет OLED).
    """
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
    """Показывает режим сети на OLED (строка 3): 'Station Mode' или 'AP Mode'.

    Вход/выход: нет. Ошибки игнорируются.
    """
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
    # --- Порядок запуска ---
    # 1) порты 1..3 выключены;
    switch.switchSetup()
    switch.set_all_switch_off()
    
    # 2) информация о сети на OLED;
    show_wlan0_ip()
    time.sleep(0.5)
    show_network_mode()

    # 3) Flask (веб-интерфейс + видео) в отдельном потоке;
    global flask_app
    flask_app = app.webapp()
    flask_app.startthread()

    # 4) LED-лента (16 светодиодов) — "дыхание" синим;
    try:
        WS2812=robotLight.Adeept_SPI_LedPixel(16, 255)
        if WS2812.check_spi_state() != 0:
            WS2812.start()
            WS2812.breath(70,70,255)
        else:
            WS2812.led_close()
    except KeyboardInterrupt:
        WS2812.led_close()
        pass

    # 5) WebSocket-сервер на порту 8888 (с повтором при ошибке старта);
    while  1:
        try:                  #Start server,waiting for client
            start_server = websockets.serve(main_logic, '0.0.0.0', 8888)
            asyncio.get_event_loop().run_until_complete(start_server)
            print('waiting for connection...')
            break
        except Exception as e:
            print(e)
            WS2812.set_all_led_color_data(0,0,0)
            WS2812.show()
        try:
            WS2812.set_all_led_color_data(0,80,255)
            WS2812.show()
        except:
            pass
    # 6) работаем, пока не остановят; при выходе гасим ленту и моторы.
    try:
        asyncio.get_event_loop().run_forever()
    except Exception as e:
        print(e)
        WS2812.set_all_led_color_data(0,0,0)
        WS2812.show()
        move.destroy()
