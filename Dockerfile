# Usar una imagen base de Python
FROM python:3.12

# Establecer el directorio de trabajo en el contenedor
WORKDIR /app

# Copiar el archivo de dependencias (requirements.txt)
COPY requirements.txt /app/

# Actualizar pip a la versión más reciente
RUN pip install --upgrade pip

# Instalar las dependencias del proyecto
RUN pip install --no-cache-dir -r requirements.txt

# Copiar el código de la aplicación al contenedor
COPY . /app/

# Exponer el puerto (se mapea dinámicamente, ver docker-compose)
EXPOSE 5000

# Definir las variables de entorno necesarias
ENV FLASK_APP=app.py
ENV FLASK_ENV=production

# Comando para ejecutar la aplicación usando Gunicorn con más tiempo para cargar PDFs
CMD ["gunicorn", "--timeout", "600", "-w", "1", "app:app", "--bind", "0.0.0.0:5000"]
