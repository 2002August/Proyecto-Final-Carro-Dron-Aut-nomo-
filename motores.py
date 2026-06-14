# -*- coding: utf-8 -*-

# =====================================================
# LIBRERÍAS NECESARIAS
# =====================================================

import RPi.GPIO as GPIO        # Librería para controlar los pines GPIO de la Raspberry Pi
import cv2                     # Librería OpenCV para procesar imágenes de la cámara
import numpy as np             # Librería para manejar arreglos y máscaras de imagen
import time                    # Librería para pausas y medición de tiempo
from picamera2 import Picamera2 # Librería para usar la cámara CSI de Raspberry Pi

# =====================================================
# CONFIGURACIÓN GENERAL
# =====================================================

# Tamaño de imagen que usará la cámara
ANCHO = 320
ALTO = 240

# Si está en True muestra la cámara en pantalla.
# Si usa la Raspberry sin monitor, póngalo en False.
MOSTRAR_CAMARA = True

# Distancia mínima para detener el carro cuando detecta un obstáculo
DISTANCIA_PARADA_CM = 5

# Velocidad principal del carro
VELOCIDAD_BASE = 65

# Velocidad mínima para que los motores no se queden sin fuerza
VELOCIDAD_MIN = 35

# Velocidad máxima permitida
VELOCIDAD_MAX = 90

# Constantes para corregir la dirección del carro
# KP corrige según qué tan lejos está el carro del centro del camino
KP = 0.45

# KD ayuda a suavizar los giros
KD = 0.25

# Zona inferior de la cámara donde se buscarán los bordes negros
# El carro mira más la parte baja porque ahí está la pista más cercana
ROI_LINEA_Y1 = 130
ROI_LINEA_Y2 = 240

# Ancho aproximado del camino blanco entre los dos bordes negros
ANCHO_CAMINO_APROX = 150

# Sensibilidad para detectar el color negro
# Si no detecta bien el negro, subir este valor
# Si detecta sombras como negro, bajar este valor
UMBRAL_NEGRO = 70

# Área mínima para considerar que detectó color rojo o verde
AREA_COLOR_MINIMA = 250

# =====================================================
# CONFIGURACIÓN DE PINES DEL CONTROLADOR L298N
# =====================================================

# Se usa numeración BCM de la Raspberry Pi
GPIO.setmode(GPIO.BCM)

# Evita mensajes de advertencia cuando se ejecuta varias veces el programa
GPIO.setwarnings(False)

# Pines del motor izquierdo
IN1 = 17
IN2 = 18
ENA = 12

# Pines del motor derecho
IN3 = 27
IN4 = 22
ENB = 13

# Pines del sensor ultrasónico HC-SR04
TRIG = 23
ECHO = 24

# Lista de pines que serán salida
pines_salida = [IN1, IN2, IN3, IN4, ENA, ENB, TRIG]

# Configurar los pines de salida
for pin in pines_salida:
    GPIO.setup(pin, GPIO.OUT)

# El pin ECHO del sensor ultrasónico es entrada
GPIO.setup(ECHO, GPIO.IN)

# =====================================================
# CONFIGURACIÓN PWM PARA LOS MOTORES
# =====================================================

# PWM permite controlar la velocidad de los motores
# Se usa frecuencia de 1000 Hz
pwm_izq = GPIO.PWM(ENA, 1000)
pwm_der = GPIO.PWM(ENB, 1000)

# Los motores inician apagados
pwm_izq.start(0)
pwm_der.start(0)

# =====================================================
# FUNCIONES DE CONTROL DE MOTORES
# =====================================================

def limitar(valor, minimo, maximo):
    """
    Esta función evita que una velocidad sea menor al mínimo
    o mayor al máximo permitido.
    """
    return max(minimo, min(maximo, valor))


def motor_izquierdo(velocidad):
    """
    Controla el motor izquierdo.
    Si la velocidad es positiva, avanza.
    Si la velocidad es negativa, retrocede.
    """

    velocidad = limitar(velocidad, -100, 100)

    if velocidad >= 0:
        GPIO.output(IN1, True)
        GPIO.output(IN2, False)
    else:
        GPIO.output(IN1, False)
        GPIO.output(IN2, True)

    pwm_izq.ChangeDutyCycle(abs(velocidad))


def motor_derecho(velocidad):
    """
    Controla el motor derecho.
    Si la velocidad es positiva, avanza.
    Si la velocidad es negativa, retrocede.
    """

    velocidad = limitar(velocidad, -100, 100)

    if velocidad >= 0:
        GPIO.output(IN3, True)
        GPIO.output(IN4, False)
    else:
        GPIO.output(IN3, False)
        GPIO.output(IN4, True)

    pwm_der.ChangeDutyCycle(abs(velocidad))


def mover(vel_izq, vel_der):
    """
    Mueve ambos motores con velocidades diferentes.
    Esto permite girar o avanzar recto.
    """
    motor_izquierdo(vel_izq)
    motor_derecho(vel_der)


def detener():
    """
    Detiene completamente el carro.
    Apaga los motores y pone los pines en bajo.
    """

    pwm_izq.ChangeDutyCycle(0)
    pwm_der.ChangeDutyCycle(0)

    GPIO.output(IN1, False)
    GPIO.output(IN2, False)
    GPIO.output(IN3, False)
    GPIO.output(IN4, False)


def girar_izquierda():
    """
    Hace que el carro gire suavemente a la izquierda.
    """
    mover(35, 70)


def girar_derecha():
    """
    Hace que el carro gire suavemente a la derecha.
    """
    mover(70, 35)

# =====================================================
# FUNCIÓN PARA MEDIR DISTANCIA CON EL SENSOR HC-SR04
# =====================================================

def medir_distancia():
    """
    Envía un pulso ultrasónico y calcula la distancia
    según el tiempo que tarda en regresar el eco.
    """

    # Asegura que TRIG inicie apagado
    GPIO.output(TRIG, False)
    time.sleep(0.0002)

    # Enviar pulso de 10 microsegundos
    GPIO.output(TRIG, True)
    time.sleep(0.00001)
    GPIO.output(TRIG, False)

    inicio = time.time()
    timeout = inicio + 0.03

    # Espera a que el pin ECHO se active
    while GPIO.input(ECHO) == 0:
        inicio = time.time()

        # Si tarda demasiado, devuelve una distancia muy grande
        if inicio > timeout:
            return 999

    fin = time.time()
    timeout = fin + 0.03

    # Espera a que el pin ECHO se apague
    while GPIO.input(ECHO) == 1:
        fin = time.time()

        # Si tarda demasiado, devuelve una distancia muy grande
        if fin > timeout:
            return 999

    # Calcula duración del eco
    duracion = fin - inicio

    # Fórmula para convertir tiempo en distancia
    distancia = (duracion * 34300) / 2

    return distancia

# =====================================================
# FUNCIÓN PARA DETECTAR SEMÁFORO
# =====================================================

def detectar_semaforo(frame_rgb):
    """
    Detecta si hay color rojo o verde en la imagen.
    Retorna:
    - "ROJO" si detecta semáforo rojo
    - "VERDE" si detecta semáforo verde
    - "NINGUNO" si no detecta nada
    """

    # Solo se analiza la parte superior de la imagen
    roi = frame_rgb[0:130, 0:ANCHO]

    # Convertir imagen de RGB a HSV para detectar colores mejor
    hsv = cv2.cvtColor(roi, cv2.COLOR_RGB2HSV)

    # Rango 1 del color rojo
    rojo_bajo1 = np.array([0, 100, 80])
    rojo_alto1 = np.array([10, 255, 255])

    # Rango 2 del color rojo
    rojo_bajo2 = np.array([170, 100, 80])
    rojo_alto2 = np.array([180, 255, 255])

    # Rango del color verde
    verde_bajo = np.array([35, 80, 80])
    verde_alto = np.array([85, 255, 255])

    # Crear máscaras para detectar rojo
    mascara_rojo1 = cv2.inRange(hsv, rojo_bajo1, rojo_alto1)
    mascara_rojo2 = cv2.inRange(hsv, rojo_bajo2, rojo_alto2)
    mascara_rojo = cv2.bitwise_or(mascara_rojo1, mascara_rojo2)

    # Crear máscara para detectar verde
    mascara_verde = cv2.inRange(hsv, verde_bajo, verde_alto)

    # Contar cantidad de pixeles rojos y verdes
    area_rojo = cv2.countNonZero(mascara_rojo)
    area_verde = cv2.countNonZero(mascara_verde)

    # Si hay suficiente rojo, se detiene
    if area_rojo > AREA_COLOR_MINIMA and area_rojo > area_verde:
        return "ROJO"

    # Si hay suficiente verde, puede continuar
    if area_verde > AREA_COLOR_MINIMA and area_verde > area_rojo:
        return "VERDE"

    return "NINGUNO"

# =====================================================
# FUNCIÓN PARA DETECTAR LOS BORDES NEGROS DEL CAMINO
# =====================================================

def detectar_centro_camino(frame_rgb):
    """
    Detecta los bordes negros de la carretera y calcula el centro
    por donde debe avanzar el carro.
    """

    # Tomar solo la parte baja de la imagen
    roi = frame_rgb[ROI_LINEA_Y1:ROI_LINEA_Y2, 0:ANCHO]

    # Convertir a HSV para detectar negro
    hsv = cv2.cvtColor(roi, cv2.COLOR_RGB2HSV)

    # Rango de color negro
    negro_bajo = np.array([0, 0, 0])
    negro_alto = np.array([180, 255, UMBRAL_NEGRO])

    # Crear máscara donde lo negro se vuelve blanco y lo demás negro
    mascara_negro = cv2.inRange(hsv, negro_bajo, negro_alto)

    # Limpiar ruido de la imagen
    kernel = np.ones((5, 5), np.uint8)
    mascara_negro = cv2.morphologyEx(mascara_negro, cv2.MORPH_OPEN, kernel)
    mascara_negro = cv2.morphologyEx(mascara_negro, cv2.MORPH_CLOSE, kernel)

    # Buscar contornos negros
    contornos, _ = cv2.findContours(
        mascara_negro,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )

    # Centro de la imagen
    centro_imagen = ANCHO // 2

    # Listas para guardar bordes detectados
    bordes_izq = []
    bordes_der = []

    # Revisar cada contorno negro encontrado
    for contorno in contornos:
        area = cv2.contourArea(contorno)

        # Ignorar manchas pequeñas
        if area < 100:
            continue

        # Obtener posición del contorno
        x, y, w, h = cv2.boundingRect(contorno)

        # Ignorar objetos muy pequeños
        if h < 10 or w < 5:
            continue

        # Centro del contorno
        cx = x + w // 2

        # Si está a la izquierda de la imagen, es borde izquierdo
        if cx < centro_imagen:
            borde_interno = x + w
            bordes_izq.append(borde_interno)

        # Si está a la derecha, es borde derecho
        else:
            borde_interno = x
            bordes_der.append(borde_interno)

    centro_camino = None

    # Si detecta ambos bordes, calcula el centro real del camino
    if len(bordes_izq) > 0 and len(bordes_der) > 0:
        borde_izq = max(bordes_izq)
        borde_der = min(bordes_der)

        if borde_der > borde_izq:
            centro_camino = (borde_izq + borde_der) // 2

    # Si solo detecta el borde izquierdo, calcula un centro aproximado
    elif len(bordes_izq) > 0:
        borde_izq = max(bordes_izq)
        centro_camino = borde_izq + (ANCHO_CAMINO_APROX // 2)

    # Si solo detecta el borde derecho, calcula un centro aproximado
    elif len(bordes_der) > 0:
        borde_der = min(bordes_der)
        centro_camino = borde_der - (ANCHO_CAMINO_APROX // 2)

    # Evita que el centro calculado se salga del ancho de la imagen
    if centro_camino is not None:
        centro_camino = limitar(centro_camino, 0, ANCHO)

    return centro_camino, mascara_negro

# =====================================================
# CONFIGURACIÓN DE LA CÁMARA CSI
# =====================================================

# Crear objeto de cámara
picam2 = Picamera2()

# Configurar tamaño y formato de imagen
config = picam2.create_preview_configuration(
    main={"size": (ANCHO, ALTO), "format": "RGB888"}
)

# Aplicar configuración
picam2.configure(config)

# Iniciar cámara
picam2.start()

# Esperar a que la cámara se estabilice
time.sleep(2)

# =====================================================
# PROGRAMA PRINCIPAL
# =====================================================

# Guarda el último error para calcular la corrección
ultimo_error = 0

# Contador para saber cuántas veces se perdió la línea
linea_perdida = 0

try:
    while True:

        # Capturar imagen de la cámara
        frame = picam2.capture_array()

        # ---------------------------------------------
        # 1. DETECTAR OBSTÁCULO
        # ---------------------------------------------

        distancia = medir_distancia()

        # Si hay un obstáculo cerca, el carro se detiene
        if distancia <= DISTANCIA_PARADA_CM:
            detener()
            print("OBSTÁCULO DETECTADO:", round(distancia, 2), "cm")
            time.sleep(0.1)
            continue

        # ---------------------------------------------
        # 2. DETECTAR SEMÁFORO
        # ---------------------------------------------

        estado_semaforo = detectar_semaforo(frame)

        # Si detecta rojo, se detiene
        if estado_semaforo == "ROJO":
            detener()
            print("SEMÁFORO ROJO - DETENIDO")
            time.sleep(0.1)
            continue

        # ---------------------------------------------
        # 3. SEGUIR EL CAMINO ENTRE BORDES NEGROS
        # ---------------------------------------------

        centro_camino, mascara = detectar_centro_camino(frame)

        # Centro de la imagen de la cámara
        centro_imagen = ANCHO // 2

        # Si encontró el camino
        if centro_camino is not None:

            # Reiniciar contador de línea perdida
            linea_perdida = 0

            # Error: diferencia entre centro del camino y centro de la imagen
            error = centro_camino - centro_imagen

            # Derivada: cambio del error actual con el error anterior
            derivada = error - ultimo_error

            # Guardar error actual
            ultimo_error = error

            # Corrección para girar
            correccion = (KP * error) + (KD * derivada)

            # Ajustar velocidad de motores según la corrección
            velocidad_izq = VELOCIDAD_BASE + correccion
            velocidad_der = VELOCIDAD_BASE - correccion

            # Limitar las velocidades
            velocidad_izq = limitar(velocidad_izq, VELOCIDAD_MIN, VELOCIDAD_MAX)
            velocidad_der = limitar(velocidad_der, VELOCIDAD_MIN, VELOCIDAD_MAX)

            # Mover el carro
            mover(velocidad_izq, velocidad_der)

            # Mostrar datos en consola para revisar comportamiento
            print(
                "Centro:", centro_camino,
                "Error:", int(error),
                "Izq:", int(velocidad_izq),
                "Der:", int(velocidad_der),
                "Dist:", round(distancia, 1),
                "Sem:", estado_semaforo
            )

            # Dibujar líneas en la cámara para ver el centro detectado
            if MOSTRAR_CAMARA:
                cv2.line(frame, (centro_imagen, 0), (centro_imagen, ALTO), (255, 0, 0), 2)
                cv2.line(frame, (centro_camino, ROI_LINEA_Y1), (centro_camino, ALTO), (0, 255, 0), 2)
                cv2.rectangle(frame, (0, ROI_LINEA_Y1), (ANCHO, ROI_LINEA_Y2), (255, 255, 0), 2)

        # Si no detecta los bordes negros
        else:
            linea_perdida += 1
            print("BORDES NO DETECTADOS")

            # Intenta buscar la línea girando hacia el último lado conocido
            if linea_perdida < 15:
                if ultimo_error > 0:
                    girar_derecha()
                else:
                    girar_izquierda()

            # Si se pierde demasiado tiempo, se detiene
            else:
                detener()

        # ---------------------------------------------
        # 4. MOSTRAR IMAGEN DE CÁMARA
        # ---------------------------------------------

        if MOSTRAR_CAMARA:
            frame_bgr = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)

            cv2.imshow("Camara carro", frame_bgr)
            cv2.imshow("Bordes negros", mascara)

            # Presionar q para cerrar el programa
            tecla = cv2.waitKey(1) & 0xFF
            if tecla == ord("q"):
                break

# Si se presiona CTRL + C, el programa se detiene correctamente
except KeyboardInterrupt:
    print("Programa detenido por el usuario")

# Esta parte siempre se ejecuta al finalizar
finally:
    detener()
    pwm_izq.stop()
    pwm_der.stop()
    GPIO.cleanup()
    picam2.stop()
    cv2.destroyAllWindows()