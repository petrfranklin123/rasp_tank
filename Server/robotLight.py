#!/usr/bin/env python3
# File name   : robotLight.py
# Description : Control lights

"""
===============================================================================
МОДУЛЬ robotLight.py — адресная LED-лента WS2812 через SPI
===============================================================================
НАЗНАЧЕНИЕ:
    Управляет адресными RGB-светодиодами WS2812/WS2812B. Лента подключена
    к линии MOSI SPI (данные формируются программно битовой "нарезкой",
    потому что WS2812 требует нестандартный тайминг).

АППАРАТНАЯ ЧАСТЬ:
    SPI-шина (по умолчанию bus=0, device=0 -> /dev/spidev0.0, MOSI = GPIO10).
    Порядок цветовых байтов задаётся параметром sequence ('GRB' по умолчанию —
    так у большинства лент WS2812B).
    Требуется включённый SPI: 'dtparam=spi=on' в /boot/firmware/config.txt.

КАК ФОРМИРУЕТСЯ СИГНАЛ:
    Каждый бит цвета WS2812 кодируется одним байтом SPI:
      0 -> 0b10000000 (короткий высокий уровень = логический 0)
      1 -> 0b11111000 (длинный высокий уровень = логическая 1)
    Функция write_ws2812_numpy8() "раздувает" массив цветов в 8 раз
    и отправляет его на частоте 6.4 МГц (bus 0) или 8 МГц (остальные).
    Есть и 4-битный вариант (write_ws2812_numpy4) — вдвое компактнее.

РЕЖИМЫ (lightMode), управляемые потоком:
    'none'    — выключено (pause)
    'breath'  — плавное "дыхание" заданным цветом
    'police'  — мигание синий/красный
    'rainbow' — радуга (реализация частичная, см. rainbowProcessing)
    'flowing' — "бегущий" огонь (реализация с ошибкой, см. flowingProcessing)

ЭКСПОРТ:
    Adeept_SPI_LedPixel(count, bright, sequence, bus, device)
        .check_spi_state()           -> 1 если SPI открыт, иначе 0
        .set_led_count(n)            — задать число светодиодов
        .set_led_brightness(b)       — яркость 0..255
        .set_all_led_color(r,g,b)    — залить все одним цветом и показать
        .set_all_led_color_data(...) — залить без показа (нужен show())
        .set_led_color(i,r,g,b)      — один светодиод и показать
        .show(mode=1)                — отправить буфер в ленту
        .breath(r,g,b) / .police() / .rainbow(...) / .flowing(...)
        .pause() / .resume()         — управление потоком
        .led_close()                 — погасить и закрыть SPI

ВАЖНО ДЛЯ ДОРАБОТОК (найденные особенности):
    * flowingProcessing() использует self.rainbow_g вместо colorFlowingG —
      цвет "течёт" неправильно (баг).
    * rainbowProcessing() выставляет lightMode='none' внутри цикла,
      поэтому радуга показывается только один кадр.
    * В set_led_brightness() при вызове из __init__ led_color ещё не создан
      корректно для всех случаев — порядок вызовов важен.
===============================================================================
"""

import time
import sys
from gpiozero import PWMOutputDevice as PWM
import threading
import spidev
import numpy

def map(x, in_min, in_max, out_min, out_max):
  """Линейный пересчёт значения из одного диапазона в другой.

  Вход:  x, in_min, in_max, out_min, out_max — числа.
  Выход: float в [out_min..out_max].
  Вспомогательная функция (в текущей логике модуля почти не используется).
  """
  return (x - in_min) * (out_max - out_min) / (in_max - in_min) + out_min

class Adeept_SPI_LedPixel(threading.Thread):
    """Поток управления LED-лентой WS2812 через SPI.

    Параметры конструктора:
      count    — количество светодиодов в ленте (в WebServer 16, в APPServer 14).
      bright   — общая яркость 0..255.
      sequence — порядок байтов цвета: 'RGB','RBG','GRB','GBR','BRG','BGR'.
      bus      — номер SPI-шины (0 по умолчанию).
      device   — номер устройства (CS) на шине (0 по умолчанию).
    """
    def __init__(self, count = 8, bright = 255, sequence='GRB', bus = 0, device = 0, *args, **kwargs):
        """Инициализация ленты: тип, количество, яркость, открытие SPI.

        Вход: см. docstring класса.
        Выход: объект (поток не запущен — нужен .start()).
        """
        self.set_led_type(sequence)
        self.set_led_count(count)
        self.set_led_brightness(bright)
        self.led_begin(bus, device)
        self.lightMode = 'none'

        self.rainbow_r = 0
        self.rainbow_g = 0
        self.rainbow_b = 0
        self.colorBreathR = 0
        self.colorBreathG = 0
        self.colorBreathB = 0
        self.colorFlowingR = 0
        self.colorFlowingG = 0
        self.colorFlowingB = 0
        self.breathSteps = 10
        self.set_all_led_color(0,0,0)
        super(Adeept_SPI_LedPixel, self).__init__(*args, **kwargs)
        self.__flag = threading.Event()
        self.__flag.clear()
    def led_begin(self, bus = 0, device = 0):
        """Открывает SPI-устройство и запоминает его состояние.

        Вход:  bus — номер шины; device — номер CS.
        Выход: нет. Устанавливает self.led_init_state = 1 (успех) или 0 (ошибка).
        При ошибке печатает подсказку, как включить SPI в raspi-config.
        """
        self.bus = bus
        self.device = device
        try:
            self.spi = spidev.SpiDev()
            self.spi.open(self.bus, self.device)
            self.spi.mode = 0
            self.led_init_state = 1
        except OSError:
            print("Please check the configuration in /boot/firmware/config.txt.")
            if self.bus == 0:
                print("You can turn on the 'SPI' in 'Interface Options' by using 'sudo raspi-config'.")
                print("Or make sure that 'dtparam=spi=on' is not commented, then reboot the Raspberry Pi. Otherwise spi0 will not be available.")
            else:
                print("Please add 'dtoverlay=spi{}-2cs' at the bottom of the /boot/firmware/config.txt, then reboot the Raspberry Pi. otherwise spi{} will not be available.".format(self.bus, self.bus))
            self.led_init_state = 0
            
    def check_spi_state(self):
        """Возвращает 1, если SPI успешно открыт, иначе 0.

        Вход:  нет.  Выход: int 0/1.
        Серверы вызывают это сразу после создания объекта:
            if WS2812.check_spi_state() != 0: ... иначе led_close().
        """
        return self.led_init_state
        
    def spi_gpio_info(self):
        """Печатает распиновку MOSI для выбранной SPI-шины (справочная функция).

        Вход/выход: нет. Полезно при подключении ленты к нестандартной шине.
        """
        if self.bus == 0:
            print("SPI0-MOSI: GPIO10(WS2812-PIN)  SPI0-MISO: GPIO9  SPI0-SCLK: GPIO11  SPI0-CE0: GPIO8  SPI0-CE1: GPIO7")
        elif self.bus == 1:
            print("SPI1-MOSI: GPIO20(WS2812-PIN)   SPI1-MISO: GPIO19  SPI1-SCLK: GPIO21  SPI1-CE0: GPIO18  SPI1-CE1: GPIO17  SPI0-CE1: GPIO16")
        elif self.bus == 2:
            print("SPI2-MOSI: GPIO41(WS2812-PIN)   SPI2-MISO: GPIO40  SPI2-SCLK: GPIO42  SPI2-CE0: GPIO43  SPI2-CE1: GPIO44  SPI2-CE1: GPIO45")
        elif self.bus == 3:
            print("SPI3-MOSI: GPIO2(WS2812-PIN)  SPI3-MISO: GPIO1  SPI3-SCLK: GPIO3  SPI3-CE0: GPIO0  SPI3-CE1: GPIO24")
        elif self.bus == 4:
            print("SPI4-MOSI: GPIO6(WS2812-PIN)  SPI4-MISO: GPIO5  SPI4-SCLK: GPIO7  SPI4-CE0: GPIO4  SPI4-CE1: GPIO25")
        elif self.bus == 5:
            print("SPI5-MOSI: GPIO14(WS2812-PIN)  SPI5-MISO: GPIO13  SPI5-SCLK: GPIO15  SPI5-CE0: GPIO12  SPI5-CE1: GPIO26")
        elif self.bus == 6:
            print("SPI6-MOSI: GPIO20(WS2812-PIN)  SPI6-MISO: GPIO19  SPI6-SCLK: GPIO21  SPI6-CE0: GPIO18  SPI6-CE1: GPIO27")
    
    def led_close(self):
        """Гасит все светодиоды и закрывает SPI-устройство.

        Вход/выход: нет. Вызывать при завершении программы.
        """
        self.set_all_led_rgb([0,0,0])
        self.spi.close()
    
    def set_led_count(self, count):
        """Задаёт количество светодиодов и пересоздаёт буферы цвета.

        Вход:  count — число светодиодов (например 16).
        Выход: нет.
        led_color          — байты, которые реально уйдут в SPI (с учётом яркости);
        led_original_color — исходные RGB без учёта яркости.
        Оба массива длиной count*3.
        """
        self.led_count = count
        self.led_color = [0,0,0] * self.led_count
        self.led_original_color = [0,0,0] * self.led_count
    
    def set_led_type(self, rgb_type):
        """Настраивает порядок байтов R/G/B под конкретную модель ленты.

        Вход:
          rgb_type — строка из ['RGB','RBG','GRB','GBR','BRG','BGR'].
        Выход:
          index — позиция строки в списке (0..5) или -1, если не распознано
                  (тогда используется порядок GRB).
        Результат: смещения led_red_offset / led_green_offset / led_blue_offset.
        """
        try:
            led_type = ['RGB','RBG','GRB','GBR','BRG','BGR']
            led_type_offset = [0x06,0x09,0x12,0x21,0x18,0x24]
            index = led_type.index(rgb_type)
            self.led_red_offset = (led_type_offset[index]>>4) & 0x03
            self.led_green_offset = (led_type_offset[index]>>2) & 0x03
            self.led_blue_offset = (led_type_offset[index]>>0) & 0x03
            return index
        except ValueError:
            self.led_red_offset = 1
            self.led_green_offset = 0
            self.led_blue_offset = 2
            return -1
    
    def set_led_brightness(self, brightness):
        """Задаёт общую яркость и пересчитывает буфер.

        Вход:  brightness — 0..255.
        Выход: нет.
        ВНИМАНИЕ: при вызове из __init__ (до set_led_count) может
        обращаться к ещё не готовым буферам — порядок вызовов важен.
        """
        self.led_brightness = brightness
        for i in range(self.led_count):
            self.set_led_rgb_data(i, self.led_original_color)
            
    def set_ledpixel(self, index, r, g, b):
        """Записывает цвет одного светодиода во внутренние буферы.

        Вход:
          index — индекс светодиода (0..count-1);
          r,g,b — цвет 0..255 (исходный, без учёта яркости).
        Выход: нет.

        В led_original_color сохраняются исходные r,g,b (по смещениям типа
        ленты), в led_color — значения, умноженные на яркость/255.
        ВАЖНО: в led_original_color по индексу index*3+offset пишется
        компонента цвета, а не сам массив — это историческое поведение.
        """
        p = [0,0,0]
        p[self.led_red_offset] = round(r * self.led_brightness / 255)
        p[self.led_green_offset] = round(g * self.led_brightness / 255)
        p[self.led_blue_offset] = round(b * self.led_brightness / 255)
        self.led_original_color[index*3+self.led_red_offset] = r
        self.led_original_color[index*3+self.led_green_offset] = g
        self.led_original_color[index*3+self.led_blue_offset] = b
        for i in range(3):
            self.led_color[index*3+i] = p[i]

    def set_led_color_data(self, index, r, g, b):
        """То же, что set_ledpixel(): записать цвет без вывода на ленту.

        Вход: index, r, g, b.  Выход: нет.
        """
        self.set_ledpixel(index, r, g, b)  
        
    def set_led_rgb_data(self, index, color):
        """Записать цвет из списка/кортежа без вывода на ленту.

        Вход: index — индекс светодиода; color — [r,g,b].
        Выход: нет.
        """
        self.set_ledpixel(index, color[0], color[1], color[2])   
        
    def set_led_color(self, index, r, g, b):
        """Записать цвет одного светодиода и СРАЗУ отправить на ленту.

        Вход: index, r, g, b.  Выход: нет.
        """
        self.set_ledpixel(index, r, g, b)
        self.show() 
        
    def set_led_rgb(self, index, color):
        """Записать цвет одного светодиода из списка и сразу показать.

        Вход: index; color=[r,g,b].  Выход: нет.
        """
        self.set_led_rgb_data(index, color)   
        self.show() 
    
    def set_all_led_color_data(self, r, g, b):
        """Залить ВСЕ светодиоды цветом (без вывода на ленту).

        Вход: r,g,b — 0..255.  Выход: нет.
        После вызова нужен show().
        """
        for i in range(self.led_count):
            self.set_led_color_data(i, r, g, b)
            
    def set_all_led_rgb_data(self, color):
        """Залить все светодиоды цветом из списка (без вывода на ленту).

        Вход: color=[r,g,b].  Выход: нет.
        """
        for i in range(self.led_count):
            self.set_led_rgb_data(i, color)   
        
    def set_all_led_color(self, r, g, b):
        """Залить все светодиоды цветом и сразу показать.

        Вход: r,g,b — 0..255.  Выход: нет.
        """
        for i in range(self.led_count):
            self.set_led_color_data(i, r, g, b)
        self.show()
        
    def set_all_led_rgb(self, color):
        """Залить все светодиоды цветом из списка и сразу показать.

        Вход: color=[r,g,b].  Выход: нет.
        """
        for i in range(self.led_count):
            self.set_led_rgb_data(i, color) 
        self.show()
    
    def write_ws2812_numpy8(self):
        """Формирует и отправляет SPI-последовательность для WS2812 (8 бит на бит).

        Вход:  нет (использует self.led_color).
        Выход: нет.

        Как работает:
          1) led_color (RGB-байты) вытягивается в одномерный массив d;
          2) создаётся массив tx длиной len(d)*8;
          3) каждый бит цвета превращается в байт SPI:
             0 -> 0x80 (короткий импульс), 1 -> 0xF8 (длинный импульс);
          4) xfer отправляет данные: на bus 0 — 6.4 МГц, иначе 8 МГц.
        Именно частотой SPI задаётся длительность бита WS2812 (~1.25 мкс).
        """
        d = numpy.array(self.led_color).ravel()        #Converts data into a one-dimensional array
        tx = numpy.zeros(len(d)*8, dtype=numpy.uint8)  #Each RGB color has 8 bits, each represented by a uint8 type data
        for ibit in range(8):                          #Convert each bit of data to the data that the spi will send
            tx[7-ibit::8]=((d>>ibit)&1)*0x78 + 0x80    #T0H=1,T0L=7, T1H=5,T1L=3   #0b11111000 mean T1(0.78125us), 0b10000000 mean T0(0.15625us)  
        if self.led_init_state != 0:
            if self.bus == 0:
                self.spi.xfer(tx.tolist(), int(8/1.25e-6))         #Send color data at a frequency of 6.4Mhz
            else:
                self.spi.xfer(tx.tolist(), int(8/1.0e-6))          #Send color data at a frequency of 8Mhz
        
    def write_ws2812_numpy4(self):
        """Альтернативный (4-битный) способ кодирования для WS2812.

        Вход/выход: нет.
        Вдвое короче по объёму передачи, но требует другого тайминга;
        включается через show(mode=0).
        """
        d=numpy.array(self.led_color).ravel()
        tx=numpy.zeros(len(d)*4, dtype=numpy.uint8)
        for ibit in range(4):
            tx[3-ibit::4]=((d>>(2*ibit+1))&1)*0x60 + ((d>>(2*ibit+0))&1)*0x06 + 0x88  
        if self.led_init_state != 0:
            if self.bus == 0:
                self.spi.xfer(tx.tolist(), int(4/1.25e-6))         
            else:
                self.spi.xfer(tx.tolist(), int(4/1.0e-6))       
        
    def show(self, mode = 1):
        """Отправляет текущий буфер цветов на ленту.

        Вход:
          mode — 1 (по умолчанию): 8-битное кодирование (write_ws2812_numpy8);
                 0: 4-битное кодирование (write_ws2812_numpy4).
        Выход: нет.
        ВСЕГДА вызывайте show() после *_data-методов, иначе изменения
        останутся только в памяти.
        """
        if mode == 1:
            write_ws2812 = self.write_ws2812_numpy8
        else:
            write_ws2812 = self.write_ws2812_numpy4
        write_ws2812()
        
    def wheel(self, pos):
        """Цветовое колесо: превращает позицию 0..255 в RGB.

        Вход:  pos — 0..255 (позиция на цветовом круге).
        Выход: [r, g, b] (список из 3 значений 0..255).
        Используется для эффекта "радуга" в тестовом блоке __main__.
        """
        if pos < 85:
            return [(255 - pos * 3), (pos * 3), 0]
        elif pos < 170:
            pos = pos - 85
            return [0, (255 - pos * 3), (pos * 3)]
        else:
            pos = pos - 170
            return [(pos * 3), 0, (255 - pos * 3)]
    
    def hsv2rgb(self, h, s, v):
        """Переводит HSV в RGB.

        Вход:
          h — тон 0..360 (градусы);
          s — насыщенность 0..100;
          v — яркость 0..100.
        Выход: [r, g, b] (0..255).
        """
        h = h % 360
        rgb_max = round(v * 2.55)
        rgb_min = round(rgb_max * (100 - s) / 100)
        i = round(h / 60)
        diff = round(h % 60)
        rgb_adj = round((rgb_max - rgb_min) * diff / 60)
        if i == 0:
            r = rgb_max
            g = rgb_min + rgb_adj
            b = rgb_min
        elif i == 1:
            r = rgb_max - rgb_adj
            g = rgb_max
            b = rgb_min
        elif i == 2:
            r = rgb_min
            g = rgb_max
            b = rgb_min + rgb_adj
        elif i == 3:
            r = rgb_min
            g = rgb_max - rgb_adj
            b = rgb_max
        elif i == 4:
            r = rgb_min + rgb_adj
            g = rgb_min
            b = rgb_max
        else:
            r = rgb_max
            g = rgb_min
            b = rgb_max - rgb_adj
        return [r, g, b]
    
    def police(self):
        """Включает режим "полицейская мигалка" (синий/красный).

        Вход:  нет.  Выход: нет. Поток просыпается и мигает, пока не
        будет вызван другой режим или pause().
        Вызывается по команде 'police'.
        """
        self.lightMode = 'police'
        self.resume()
        
    def breath(self, R_input, G_input, B_input):
        """Включает режим "дыхание" заданным цветом.

        Вход:
          R_input, G_input, B_input — цвет 0..255.
        Выход: нет.
        Вызывается при старте серверов (breath(70,70,255) — синеватое
        "дыхание") и при выключении режима 'police'.
        """
        self.lightMode = 'breath'
        self.colorBreathR = R_input
        self.colorBreathG = G_input
        self.colorBreathB = B_input
        self.resume()    
    
    def rainbow(self, R_input, G_input, B_input):
        """Включает режим "радуга" (начальные значения цвета).

        Вход:  R_input, G_input, B_input — стартовые компоненты.
        Выход: нет.
        ВНИМАНИЕ: rainbowProcessing() сейчас завершает режим после одного
        кадра — эффект фактически не работает. Точка для доработки.
        """
        self.lightMode = 'rainbow'
        self.rainbow_r = R_input
        self.rainbow_g = G_input
        self.rainbow_b = B_input
        self.resume()

    def flowing(self, R_input, G_input, B_input):
        """Включает режим "бегущий огонь" заданным цветом.

        Вход:  R_input, G_input, B_input — цвет 0..255.
        Выход: нет.
        ВНИМАНИЕ: в flowingProcessing() используется self.rainbow_g вместо
        colorFlowingG — цвет течёт неправильно (баг, см. шапку модуля).
        """
        self.lightMode = 'flowing'
        self.colorFlowingR = R_input
        self.colorFlowingG = G_input
        self.colorFlowingB = B_input
        self.resume()
            
    def resume(self):
        """Будит поток (разрешает выполнение lightChange())."""
        self.__flag.set()

    def pause(self):
        """Останавливает эффект: гасит ленту и усыпляет поток.

        Вход/выход: нет. lightMode становится 'none'.
        """
        self.lightMode = 'none'
        self.set_all_led_color_data(0,0,0)
        self.__flag.clear()

    def breathProcessing(self):
        """Реализация режима 'breath': плавно наращивает яркость от 0 до
        заданного цвета за breathSteps шагов, затем плавно гасит.

        Вход/выход: нет. Работает в цикле, пока lightMode == 'breath'.
        Шаг: 0.03 с (полный цикл ~0.6 с).
        """
        while self.lightMode == 'breath':
            for i in range(0,self.breathSteps):
                if self.lightMode != 'breath':
                    break
                self.set_all_led_color(self.colorBreathR*i/self.breathSteps, self.colorBreathG*i/self.breathSteps, self.colorBreathB*i/self.breathSteps)
                time.sleep(0.03)
            for i in range(0,self.breathSteps):
                if self.lightMode != 'breath':
                    break
                self.set_all_led_color(self.colorBreathR-(self.colorBreathR*i/self.breathSteps), self.colorBreathG-(self.colorBreathG*i/self.breathSteps), self.colorBreathB-(self.colorBreathB*i/self.breathSteps))
                time.sleep(0.03)

    def policeProcessing(self):
        """Реализация режима 'police': 3 вспышки синим, пауза,
        3 вспышки красным, пауза — и так по кругу.

        Вход/выход: нет. Работает, пока lightMode == 'police'.
        """
        while self.lightMode == 'police':
            for i in range(0,3):
                self.set_all_led_color_data(0,0,255)
                self.show()
                time.sleep(0.05)
                self.set_all_led_color_data(0,0,0)
                self.show()
                time.sleep(0.05)
            if self.lightMode != 'police':
                break
            time.sleep(0.1)
            for i in range(0,3):
                self.set_all_led_color_data(255,0,0)
                self.show()
                time.sleep(0.05)
                self.set_all_led_color_data(0,0,0)
                self.show()
                time.sleep(0.05)
            time.sleep(0.1)


    def rainbowProcessing(self):
        """Реализация режима 'rainbow' — НЕПОЛНАЯ (см. примечание).

        Вход/выход: нет.
        БАГ: внутри цикла выставляется self.lightMode = 'none', поэтому
        выполняется только одна итерация и режим сразу завершается.
        Для рабочей радуги нужно убрать эту строку и добавить задержку.
        """
        while self.lightMode == 'rainbow':
            for i in range(self.led_count):
                self.rainbow_r = self.rainbow_r + i * 10
                self.rainbow_g = self.rainbow_g + i * 10
                self.rainbow_b = self.rainbow_b + i * 10
                if self.rainbow_r > 255:
                    self.rainbow_r -= 255
                if self.rainbow_g > 255:
                    self.rainbow_g -= 255
                if self.rainbow_b > 255:
                    self.rainbow_b -= 255
                self.set_led_color(i, self.rainbow_r,self.rainbow_g,self.rainbow_b)
                self.show()
                self.lightMode = 'none'

    def flowingProcessing(self):
        """Реализация режима 'flowing' ("бегущий огонь").

        Вход/выход: нет.
        БАГ: цвет задаётся как (colorFlowingR, self.rainbow_g, colorFlowingR) —
        зелёная компонента берётся из rainbow_g, а синяя дублирует красную.
        Правильно: (colorFlowingR, colorFlowingG, colorFlowingB).
        Также show() вызывается ПОСЛЕ sleep — огонь "перескакивает".
        """
        while self.lightMode == 'flowing':
            self.set_all_led_rgb_data([0, 0, 0])
            for i in range(self.led_count):
                self.set_led_color(i, self.colorFlowingR,self.rainbow_g,self.colorFlowingR)
                time.sleep(0.2)
                self.show()
            time.sleep(0.2)            
            
    def lightChange(self):
        """Диспетчер эффектов: выбирает обработчик по lightMode.
        Вызывается из run() после resume().
        """
        if self.lightMode == 'none':
            self.pause()
        elif self.lightMode == 'police':
            self.policeProcessing()
        elif self.lightMode == 'breath':
            self.breathProcessing()    
        elif self.lightMode == 'rainbow':
            self.rainbowProcessing()
        elif self.lightMode == 'flowing':
            self.flowingProcessing()

    def run(self):
        """Тело потока: ждёт resume(), выполняет текущий эффект, повторяет."""
        while 1:
            self.__flag.wait()
            self.lightChange()
            pass

if __name__ == '__main__':
    # Самопроверка: перебор цветов, плавная яркость и "радуга".
    import time
    import os
    print("spidev version is ", spidev.__version__)
    print("spidev device as show:")
#    os.system("ls /dev/spi*")
    
    led = Adeept_SPI_LedPixel(8, 255)              # Use MOSI for /dev/spidev0 to drive the lights

    try:
        if led.check_spi_state() != 0:
            led.set_led_count(8)
            led.set_all_led_color_data(255, 0, 0)
            led.show()
            time.sleep(0.5)
            led.set_all_led_rgb_data([0, 255, 0])
            led.show()
            time.sleep(0.5)
            led.set_all_led_color(0, 0, 255)
            time.sleep(0.5)
            led.set_all_led_rgb([0, 255, 255])
            time.sleep(0.5)

            led.set_led_count(12)
            led.set_all_led_color_data(255, 255, 0)
            for i in range(255):
                led.set_led_brightness(i)
                led.show()
                time.sleep(0.005)
            for i in range(255):
                led.set_led_brightness(255-i)
                led.show()
                time.sleep(0.005)
                  
            led.set_led_brightness(20)
            while True:
                for j in range(255):
                    for i in range(led.led_count):
                        led.set_led_rgb_data(i, led.wheel((round(i * 255 / led.led_count) + j)%256))
                    led.show()
                    time.sleep(0.002)
        else:
            led.led_close()
    except KeyboardInterrupt:
        led.led_close()
