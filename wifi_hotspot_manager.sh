#!/bin/bash
# =============================================================================
# МОДУЛЬ wifi_hotspot_manager.sh — автовыбор режима WiFi при загрузке
# =============================================================================
# НАЗНАЧЕНИЕ:
#   Скрипт запускается systemd-сервисом wifi-hotspot-manager.service
#   (создаётся в setup.py). Логика:
#     1) если удалось подключиться к заранее настроенной WiFi-сети
#        (preconfigured/netplan) — работаем в режиме клиента;
#     2) если подключиться не удалось — поднимаем собственную точку доступа
#        Adeept_Robot, к которой подключается телефон/ПК для управления.
#
# ВХОД:  профили соединений NetworkManager (аргументов командной строки нет).
# ВЫХОД: код 0 при успешном подключении к WiFi, иначе — запущенная точка доступа.
#        Весь вывод идёт в журнал systemd (journalctl -u wifi-hotspot-manager).
#
# ТРЕБУЕТ: NetworkManager (nmcli) и права root (запуск из systemd).
# =============================================================================

# Configuration parameters - modify these values according to your needs
# --- Конфигурационные параметры (при необходимости меняйте здесь) ------------
SYSTEM_WIFI_CONN="preconfigured"  # Default connection name for Bookworm system
HOTSPOT_SSID="Adeept_Robot"       # Имя точки доступа, которую поднимает робот
HOTSPOT_PASSWORD="12345678"  # At least 8 characters — пароль WPA2 (мин. 8 символов)
HOTSPOT_INTERFACE="wlan0"         # Сетевой интерфейс WiFi
WIFI_AP_GATEWAY="192.168.4.1"     # IP-адрес робота в режиме точки доступа

# Wait for network service to be ready
# --- Ожидание готовности NetworkManager --------------------------------------
echo "Waiting for network service to start..."
# nmcli general status вернёт ошибку, пока демон не поднялся — ждём в цикле.
while ! nmcli general status > /dev/null 2>&1; do
    sleep 1
done

#update connection name for Bookworm or Trixie
# --- Определение имени системного WiFi-соединения ----------------------------
# В Bookworm/Trixie соединение обычно называется "preconfigured" или "netplan-*".
# Функция печатает имя первого подходящего соединения (используется в $(...)).
get_system_wifi_conn() {
    nmcli connection show | grep -E 'preconfigured|netplan' | awk '{print $1}'
}
SYSTEM_WIFI_CONN=$(get_system_wifi_conn)

# Check WiFi connection status (for preconfigured connection)
# --- Проверка, активно ли системное WiFi-соединение --------------------------
# Выход: 0 — соединение активно, иначе 1 (код возврата grep -q).
check_wifi_connection() {
    # Check if preconfigured connection is active
    nmcli connection show --active | grep -q "$SYSTEM_WIFI_CONN"
    return $?
}

# Get SSID of system preconfigured connection
# --- Получение SSID системного соединения ------------------------------------
# Выход: SSID (строка) в stdout, например "MyHomeWiFi".
get_preconfigured_ssid() {
    nmcli connection show "$SYSTEM_WIFI_CONN" | grep "ssid" | awk '{print $2}'
}

# Connect to system preconfigured WiFi
# --- Подключение к системной WiFi-сети ---------------------------------------
# Вход:  глобальные SYSTEM_WIFI_CONN, HOTSPOT_INTERFACE.
# Выход: 0 — подключились, 1 — соединения нет или подключиться не удалось.
connect_wifi() {
    local ssid=$(get_preconfigured_ssid)
    echo "Attempting to connect to system preconfigured WiFi: $ssid (connection name: $SYSTEM_WIFI_CONN)"
    
    # Check if connection exists
    # Профиль соединения должен существовать в NetworkManager.
    if ! nmcli connection show | grep -q "$SYSTEM_WIFI_CONN"; then
        echo "Error: System preconfigured connection $SYSTEM_WIFI_CONN does not exist"
        return 1
    fi
    
    # Attempt connection
    # Активируем соединение на интерфейсе wlan0.
    nmcli connection up "$SYSTEM_WIFI_CONN" ifname "$HOTSPOT_INTERFACE"
    
    # Wait for connection to complete
    # Даём время на ассоциацию и DHCP (10 секунд).
    sleep 10
    
    # Check if connection was successful
    if check_wifi_connection; then
        echo "System preconfigured WiFi connected successfully"
        return 0
    else
        echo "Failed to connect to system preconfigured WiFi"
        return 1
    fi
}

# Start hotspot
# --- Поднятие точки доступа ---------------------------------------------------
# Вход:  HOTSPOT_SSID, HOTSPOT_PASSWORD, HOTSPOT_INTERFACE, WIFI_AP_GATEWAY.
# Выход: точка доступа активна; робот доступен по адресу WIFI_AP_GATEWAY
#        (веб-интерфейс на порту 5000).
start_hotspot() {
    echo "Starting hotspot: $HOTSPOT_SSID"
    
    # First shut down any existing hotspot connection
    # Если профиль с таким именем уже есть — сначала гасим его.
    if nmcli connection show | grep -q "$HOTSPOT_SSID"; then
        nmcli connection down "$HOTSPOT_SSID"
    fi
    
    # Create or modify hotspot configuration
    # Создаём профиль соединения, если его ещё нет.
    if ! nmcli connection show | grep -q "$HOTSPOT_SSID"; then
        nmcli connection add type wifi con-name "$HOTSPOT_SSID" ifname "$HOTSPOT_INTERFACE" ssid "$HOTSPOT_SSID"
    fi
    
    # Configure hotspot parameters
    #   autoconnect no      — не поднимать автоматически (управляем вручную);
    #   wifi.mode ap        — режим точки доступа;
    #   wpa-psk + psk       — защита WPA2 и пароль;
    #   ipv4.method shared  — раздавать IP/DHCP клиентам (NAT в интернет);
    #   ipv6.method ignore  — IPv6 не используем.
    nmcli connection modify "$HOTSPOT_SSID" connection.autoconnect no 
    nmcli connection modify "$HOTSPOT_SSID" wifi.mode ap
    nmcli connection modify "$HOTSPOT_SSID" wifi-sec.key-mgmt wpa-psk
    nmcli connection modify "$HOTSPOT_SSID" wifi-sec.psk "$HOTSPOT_PASSWORD"
    nmcli connection modify "$HOTSPOT_SSID" ipv4.addresses "$WIFI_AP_GATEWAY/24"
    nmcli connection modify "$HOTSPOT_SSID" ipv4.method shared
    nmcli connection modify "$HOTSPOT_SSID" ipv6.method ignore
    
    # Start the hotspot
    # Активируем точку доступа на wlan0.
    nmcli connection up "$HOTSPOT_SSID" ifname "$HOTSPOT_INTERFACE"
    
    echo "Hotspot started successfully"
}

# Main logic
# --- Основная логика ----------------------------------------------------------
# Вход: нет. Выход: 0 (режим WiFi-клиента) либо результат start_hotspot().
main() {
    # First disconnect all possible connections
    # Сбрасываем текущие соединения, чтобы начать с чистого состояния.
    nmcli connection down id "$SYSTEM_WIFI_CONN" > /dev/null 2>&1
    nmcli connection down id "$HOTSPOT_SSID" > /dev/null 2>&1
    
    # Attempt to connect to system preconfigured WiFi
    # Если подключились к известной сети — выходим успешно.
    if connect_wifi; then
        exit 0
    fi
    
    # If WiFi connection fails, start hotspot
    # Иначе поднимаем свою точку доступа Adeept_Robot.
    start_hotspot
}

# Execute main logic
# --- Запуск -------------------------------------------------------------------
main
