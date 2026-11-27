#!/usr/bin/python3
# File name   : Ultrasonic.py
# Description : Detection distance and tracking with ultrasonic
# Website     : www.gewbot.com
# Author      : William
# Date        : 2019/08/28
"""
===============================================================================
МОДУЛЬ info.py — телеметрия Raspberry Pi (температура, CPU, RAM, swap)
===============================================================================
НАЗНАЧЕНИЕ:
    Собирает системную информацию, которую серверы отправляют клиенту
    по команде 'get_info' (блок с CPU Temp / CPU Usage / RAM Usage в GUI и Web).

ИСПОЛЬЗУЕТСЯ В:
    WebServer.recv_msg, APPServer.recv_msg, GUIServer.recv_msg.

ЗАВИСИМОСТИ:
    psutil — кроссплатформенная библиотека системной статистики.

ОСОБЕННОСТЬ:
    Все функции возвращают СТРОКИ (str), чтобы их можно было без
    преобразований отправить в JSON клиенту.
===============================================================================
"""

import psutil

def get_cpu_tempfunc():
    """Возвращает температуру CPU в градусах Цельсия.

    Вход:  нет.
    Выход: str — температура с одним знаком после запятой (например '52.3').
    Источник: /sys/class/thermal/thermal_zone0/temp (значение в миллиградусах,
              поэтому делится на 1000).
    """
    result = 0
    mypath = "/sys/class/thermal/thermal_zone0/temp"
    with open(mypath, 'r') as mytmpfile:
        for line in mytmpfile:
            result = line

    result = float(result)/1000
    result = round(result, 1)
    return str(result)


def get_gpu_tempfunc():
    """Возвращает температуру GPU как строку.

    Вход:  нет.
    Выход: str вида '48.0\\'C' (из вывода vcgencmd, префикс 'temp=' удалён).
    ПРИМЕЧАНИЕ: на новых системах /opt/vc/bin/vcgencmd может отсутствовать —
                функция не используется серверами и оставлена как утилита.
    """
    res = os.popen('/opt/vc/bin/vcgencmd measure_temp').readline()
    return res.replace("temp=", "")


def get_cpu_use():
    """Возвращает загрузку CPU в процентах.

    Вход:  нет.
    Выход: str — процент загрузки (например '12.5').
    ПРИМЕЧАНИЕ: psutil.cpu_percent() без аргумента считает загрузку с момента
                предыдущего вызова, поэтому первый вызов может вернуть 0.0.
    """
    cpu_cent = psutil.cpu_percent()
    return str(cpu_cent)


def get_ram_info():
    """Возвращает использование оперативной памяти в процентах.

    Вход:  нет.
    Выход: str — процент занятой RAM (например '31.2').
    """
    ram_cent = psutil.virtual_memory()[2]
    return str(ram_cent)


def get_swap_info():
    """Возвращает использование swap-памяти в процентах.

    Вход:  нет.
    Выход: str — процент занятого swap.
    """
    swap_cent = psutil.swap_memory()[3]
    return str(swap_cent)
