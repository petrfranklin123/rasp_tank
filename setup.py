#!/usr/bin/python3
# coding=utf-8
# File name   : setup.py
# Author      : Devin
"""
===============================================================================
МОДУЛЬ setup.py — установка ПО и автозапуска на Raspberry Pi
===============================================================================
НАЗНАЧЕНИЕ:
    Однократный скрипт настройки робота. Выполняет:
      1) установку системных пакетов (apt): i2c-tools, gpiozero, picamera2,
         OpenCV и др.;
      2) установку Python-библиотек (pip): adafruit-*, flask, numpy, websockets,
         pyzmq, luma.oled, spidev, psutil;
      3) копирование wifi_hotspot_manager.sh и создание systemd-сервиса
         wifi-hotspot-manager.service (автовыбор WiFi/точка доступа);
      4) создание ~/startup.sh и сервиса Adeept_Robot.service —
         автозапуск Server/WebServer.py;
      5) перезагрузку (sudo reboot).

ПЕРЕМЕННЫЕ ОКРУЖЕНИЯ/ПУТИ:
    username   — пользователь, запустивший sudo;
    user_home  — его домашний каталог (например /home/pi);
    thisPath   — абсолютный путь к каталогу проекта.

ЛОГИКА ВЫБОРА PIP-КОМАНД:
    если версия Debian <= 11 — commands_pip_1 (без --break-system-packages),
    иначе commands_pip_2 (с флагом, для Bookworm и новее).

ВАЖНО:
    * Скрипт требует sudo и интернет.
    * apt/pip-команды повторяются до 3 раз при ошибке.
    * В конце ВСЕГДА выполняется reboot — запускайте осознанно.
    * Путь /home/pi в сервисах захардкожен (при другом имени пользователя
      сервисы не заработают без правки).

ЗАПУСК:  sudo python3 setup.py
===============================================================================
"""

import os
import time
import subprocess


username = os.popen("echo ${SUDO_USER:-$(who -m | awk '{ print $1 }')}").readline().strip() # pi
user_home = os.popen('getent passwd %s | cut -d: -f 6'%username).readline().strip()         # home
 
curpath = os.path.realpath(__file__)
thisPath = "/" + os.path.dirname(curpath)

print(thisPath)

def replace_num(file,initial,new_num):
    """Заменяет строку, начинающуюся с initial, на new_num в указанном файле.

    Вход:
      file    — путь к файлу;
      initial — префикс искомой строки;
      new_num — новое содержимое строки (число/строка).
    Выход: нет. Файл перезаписывается целиком.
    В setup.py сейчас не используется (вспомогательная функция).
    """
    newline=""
    str_num=str(new_num)
    with open(file,"r") as f:
        for line in f.readlines():
            if(line.find(initial) == 0):
                line = (str_num+'\n')
            newline += line
    with open(file,"w") as f:
        f.writelines(newline)


def run_command(cmd=""):
    """Выполняет shell-команду и возвращает (код возврата, вывод).

    Вход:  cmd — строка команды.
    Выход: (status, result) — status = None при успехе, иначе код ошибки;
           result — stdout+stderr как строка.
    ВНИМАНИЕ: p.poll() вызывается сразу после чтения вывода — для
    длительных команд статус может быть None даже при ошибке.
    """
    import subprocess
    p = subprocess.Popen(
        cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    result = p.stdout.read().decode('utf-8')
    status = p.poll()
    return status, result

def check_rpi_model():
    """Определяет поколение Raspberry Pi по /proc/device-tree/model.

    Вход:  нет.
    Выход: 3, 4 или None (другие модели).
    """
    _, result = run_command("cat /proc/device-tree/model |awk '{print $3}'")
    result = result.strip()
    if result == '3':
        return int(3)
    elif result == '4':
        return int(4)
    else:
        return None

def check_raspbain_version():
    """Возвращает мажорную версию Debian (Raspberry Pi OS).

    Вход:  нет.
    Выход: int — 11 (Bullseye), 12 (Bookworm) и т.д.
    Используется для выбора набора pip-команд.
    """
    _, result = run_command("cat /etc/debian_version|awk -F. '{print $1}'")
    return int(result.strip())

def check_python_version():
    """Возвращает версию Python как кортеж (major, minor, micro).

    Вход:  нет.  Выход: (int, int, int).
    """
    import sys
    major = int(sys.version_info.major)
    minor = int(sys.version_info.minor)
    micro = int(sys.version_info.micro)
    return major, minor, micro

def check_os_bit():
    """Возвращает разрядность ОС (32 или 64) через getconf LONG_BIT.

    Вход:  нет.  Выход: int (32/64).
    """
    '''
    # import platform
    # machine_type = platform.machine() 
    latest bullseye uses a 64-bit kernel
    This method is no longer applicable, the latest raspbian will uses 64-bit kernel 
    (kernel 6.1.x) by default, "uname -m" shows "aarch64", 
    but the system is still 32-bit.
    '''
    _ , os_bit = run_command("getconf LONG_BIT")
    return int(os_bit)

def check_systemctl_service(service_name):
    """Проверяет, активен ли systemd-сервис.

    Вход:  service_name — имя сервиса (например 'Adeept_Robot.service').
    Выход: True, если `systemctl is-active` вернул 'active', иначе False.
    """
    return subprocess.run(
            ["systemctl", "is-active", service_name],
            capture_output=True, text=True
        ).stdout.strip() == "active"

# ---------------------------------------------------------------------------
# 1) Системные пакеты (apt). Повтор до 3 раз при ошибке.
#    -y = без подтверждения; i2c-tools нужен для проверки PCA9685,
#    python3-picamera2 — для камеры, python3-opencv — для CV.
# ---------------------------------------------------------------------------
commands_apt = [
"sudo apt-get update",
"sudo apt-get install -y i2c-tools",
"sudo apt-get install python3-gpiozero python3-pigpio",
"sudo apt-get install -y python3-pyqt5 python3-opengl",
"sudo apt-get install -y python3-picamera2",
"sudo apt-get install -y python3-opencv",
"sudo apt-get install -y opencv-data",

]
mark_apt = 0
for x in range(3):
    for command in commands_apt:
        if os.system(command) != 0:
            print("Error running installation step apt")
            mark_apt = 1
    if mark_apt == 0:
        break

# ---------------------------------------------------------------------------
# 2) Python-библиотеки (pip).
#    Набор 1 — для Debian <= 11, набор 2 — для Debian >= 12
#    (там pip требует --break-system-packages из-за PEP 668).
# ---------------------------------------------------------------------------
commands_pip_1 = [
"sudo pip3 install adafruit-circuitpython-motor",
"sudo pip3 install adafruit-circuitpython-pca9685",
"sudo -H pip3 install --upgrade luma.oled",
"sudo pip3 install spidev",
"sudo pip3 install flask",
"sudo pip3 install flask_cors",
"sudo pip3 install numpy",
"sudo pip3 install pyzmq",
"sudo pip3 install imutils zmq pybase64 psutil",
"sudo pip3 install websockets==13.0",
"sudo pip3 install adafruit-circuitpython-ads7830",
"sudo pip3 install adafruit-circuitpython-busdevice adafruit-circuitpython-ssd1306",
]
commands_pip_2 = [
"sudo pip3 install adafruit-circuitpython-motor --break-system-packages",
"sudo pip3 install adafruit-circuitpython-pca9685 --break-system-packages",
"sudo -H pip3 install --upgrade luma.oled --break-system-packages",
"sudo pip3 install spidev --break-system-packages",
"sudo pip3 install flask --break-system-packages",
"sudo pip3 install flask_cors --break-system-packages",
"sudo pip3 install numpy --break-system-packages",
"sudo pip3 install pyzmq --break-system-packages",
"sudo pip3 install imutils zmq pybase64 psutil --break-system-packages",
"sudo pip3 install websockets==13.0 --break-system-packages",
"sudo pip3 install adafruit-circuitpython-ads7830 --break-system-packages",
"sudo pip3 install adafruit-circuitpython-busdevice adafruit-circuitpython-ssd1306 --break-system-packages",
]
# Проверка успешности pip: 0 — всё установилось, 1 — была ошибка.
mark_pip = 0
# Определяем версию Debian, чтобы выбрать правильный набор pip-команд.
OS_version = check_raspbain_version()
if OS_version <= 11:
    for x in range(3):
        for command in commands_pip_1:
            if os.system(command) != 0:
                print("Error running installation step pip")
                mark_pip = 1
        if mark_pip == 0:
            break
else:
    for x in range(3):
        for command in commands_pip_2:
            if os.system(command) != 0:
                print("Error running installation step pip")
                mark_pip = 1
        if mark_pip == 0:
            break

# ---------------------------------------------------------------------------
# 3) Служба wifi-hotspot-manager: при загрузке пытается подключиться к
#    известной WiFi-сети, а если не удалось — поднимает точку доступа
#    Adeept_Robot (см. wifi_hotspot_manager.sh).
#    Сервис создаётся только если его ещё нет в системе.
# ---------------------------------------------------------------------------
wifi_service_name="wifi-hotspot-manager.service"
if not check_systemctl_service(wifi_service_name):
    # Копируем скрипт в /home/pi и делаем его исполняемым.
    os.system(f"sudo cp {thisPath}/wifi_hotspot_manager.sh /home/pi")
    os.system("sudo chmod +x /home/pi/wifi_hotspot_manager.sh")

    # Описание unit-файла systemd:
    #   Type=oneshot        — скрипт выполняется один раз и завершается;
    #   RemainAfterExit=yes  — сервис считается "активным" после выхода скрипта;
    #   After/Wants          — ждём готовности сети и NetworkManager.
    wifi_service_content="""[Unit]
Description=WiFi and Hotspot Manager Service
After=network.target NetworkManager.service
Wants=NetworkManager.service

[Service]
Type=oneshot
ExecStart=/home/pi/wifi_hotspot_manager.sh  
User=root
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
"""
    # system-level services must be placed in this directory
    # (файлы системных сервисов лежат в /etc/systemd/system/)
    wifi_service_file_path = "/etc/systemd/system/" + wifi_service_name 

    try:
        # Пишем unit-файл (нужны права root, скрипт запускается через sudo).
        with open(wifi_service_file_path, "w") as f:
            f.write(wifi_service_content)
        print(f"Service file created: {wifi_service_file_path}")

        # Стандартные права на unit-файл.
        os.chmod(wifi_service_file_path, 0o644)

        # Перечитываем конфиг systemd и включаем сервис в автозапуск.
        subprocess.run(["sudo", "systemctl", "daemon-reload"], check=True)
        subprocess.run(["sudo", "systemctl", "enable", wifi_service_name], check=True)

        print(f"Service {wifi_service_name} has been enabled and started")
    except subprocess.CalledProcessError as e:
        print(f"Command execution failed: {e}")
    except Exception as e:
        print(f"An error occurred: {e}")


# ---------------------------------------------------------------------------
# 4) Служба Adeept_Robot: автозапуск основного сервера робота
#    (Server/WebServer.py) через скрипт ~/startup.sh после загрузки.
# ---------------------------------------------------------------------------
robot_service_name="Adeept_Robot.service"
if not check_systemctl_service(robot_service_name):
    # startup.sh: пауза 5 с (даём подняться сети/периферии) и запуск WebServer.
    try:
        os.system("sudo touch /"+ user_home +"/startup.sh")
        with open("/"+ user_home +"/startup.sh",'w') as file_to_write:
            #you can choose how to control the robot
            file_to_write.write("#!/bin/sh\nsleep 5\nsudo python3 " + thisPath + "/Server/WebServer.py")
    except:
        pass
    os.system("sudo chmod 777 /"+ user_home +"/startup.sh")

    # Unit-файл автозапуска:
    #   After=wifi-hotspot-manager.service — стартуем после настройки сети;
    #   WorkingDirectory=/home/pi, ExecStart=/home/pi/startup.sh — захардкоженные
    #   пути (при другом пользователе их нужно поправить).
    robot_service_content=f"""[Unit]
Description=Auto-start robot control script
After={wifi_service_name} 

[Service]
Type=simple
User=root
WorkingDirectory=/home/pi
ExecStart=/home/pi/startup.sh  
Restart=no

[Install]
WantedBy=multi-user.target
"""

    # Path for the service file (system-level services must be placed in this directory)
    robot_service_file_path = "/etc/systemd/system/" + robot_service_name 

    try:
        # Пишем unit-файл робота (требуются права root).
        with open(robot_service_file_path, "w") as f:
            f.write(robot_service_content)
        print(f"Service file created: {robot_service_file_path}")

        # Стандартные права на unit-файл.
        os.chmod(robot_service_file_path, 0o644)

        # Перечитываем конфиг systemd и включаем автозапуск сервера робота.
        subprocess.run(["sudo", "systemctl", "daemon-reload"], check=True)
        subprocess.run(["sudo", "systemctl", "enable", robot_service_name], check=True)

        print(f"Service {robot_service_name} has been enabled and started")
    except subprocess.CalledProcessError as e:
        print(f"Command execution failed: {e}")
    except Exception as e:
        print(f"An error occurred: {e}")

# ---------------------------------------------------------------------------
# 5) Итог: сообщаем об успешной установке и ПЕРЕЗАГРУЖАЕМ плату.
#    После перезагрузки сервисы запустятся автоматически.
# ---------------------------------------------------------------------------
print('The program in Raspberry Pi has been installed, disconnected and restarted. \nYou can now power off the Raspberry Pi to install the camera and driver board (Robot HAT). \nAfter turning on again, the Raspberry Pi will automatically run the program to set the servos port signal to turn the servos to the middle position, which is convenient for mechanical assembly.')
print('restarting...')
os.system("sudo reboot")