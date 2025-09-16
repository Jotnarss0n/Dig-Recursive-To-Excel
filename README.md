# Dig-Recursive-To-Excel
Lee una lista de dominios desde un fichero .txt (una entrada por línea), hace consultas DNS (A y AAAA)
para cada dominio, realiza peticiones HTTP a los puertos 80, 8080 (HTTP) y 443 (HTTPS) y exporta los resultados a
un fichero Excel.


Cambios solicitados por el usuario:
- Desactivar la verificación de certificados para HTTPS (verify=False) y suprimir la advertencia
InsecureRequestWarning que genera urllib3.
- Mostrar progreso en la terminal a medida que se procesan los dominios.


Uso:
python3 dig_recursive_to_excel.py dominios.txt -o resultados.xlsx --workers 20 --timeout 5


Dependencias:
pip install dnspython requests pandas openpyxl


Notas:
- El script utiliza dns.resolver (dnspython) para resolver A/AAAA usando el resolvedor del sistema.
- Para pruebas HTTPS se desactiva la verificación de certificados por defecto (verify=False). Además
se suprimen las advertencias `InsecureRequestWarning` para evitar ruidos en la salida.
