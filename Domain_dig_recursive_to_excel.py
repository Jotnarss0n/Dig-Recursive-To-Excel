#!/usr/bin/env python3
"""
dig_recursive_to_excel.py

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
"""

import argparse
import concurrent.futures
import sys
from typing import List, Dict, Optional

import dns.resolver
import pandas as pd
import requests
import urllib3
from urllib3.exceptions import InsecureRequestWarning

# Suprimir warnings de certificados no verificados (InsecureRequestWarning)
urllib3.disable_warnings(InsecureRequestWarning)


def read_domains(path: str) -> List[str]:
    with open(path, "r", encoding="utf-8") as f:
        lines = [l.strip() for l in f if l.strip() and not l.startswith("#")]
    # Normalizar quitando protocolo si el usuario lo puso
    normalized = []
    for d in lines:
        if d.startswith("http://") or d.startswith("https://"):
            d = d.split("://", 1)[1]
        # quitar path si existiera
        d = d.split("/", 1)[0]
        normalized.append(d)
    return normalized


def resolve_domain(domain: str, timeout: float = 5.0) -> List[str]:
    """Resuelve A y AAAA para el dominio usando dnspython y el resolver del sistema.
    Devuelve lista de ips (strings)."""
    resolver = dns.resolver.Resolver()
    resolver.lifetime = timeout
    ips = []
    try:
        for rtype in ("A", "AAAA"):
            try:
                answers = resolver.resolve(domain, rtype)
                for rr in answers:
                    # En dnspython los atributos son diferentes según el tipo
                    addr = getattr(rr, 'address', None) or getattr(rr, 'to_text', lambda: str(rr))()
                    ips.append(addr)
            except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN, dns.resolver.NoNameservers, dns.exception.Timeout):
                continue
    except Exception:
        pass
    # Deduplicate while preserving order
    seen = set()
    uniq = []
    for ip in ips:
        if ip not in seen:
            seen.add(ip)
            uniq.append(ip)
    return uniq


def http_status(domain: str, port: int, timeout: float = 5.0) -> Optional[int]:
    """Realiza una petición HTTP o HTTPS dependiendo del puerto y devuelve el status code.
    En caso de error devuelve None. Se omite la verificación de certificado para HTTPS.
    """
    try:
        if port == 443:
            url = f"https://{domain}/"
            r = requests.get(url, timeout=timeout, verify=False)
        else:
            url = f"http://{domain}:{port}/" if port != 80 else f"http://{domain}/"
            r = requests.get(url, timeout=timeout)
        return r.status_code
    except requests.exceptions.RequestException:
        return None


def process_domain(domain: str, timeout: float = 5.0) -> Dict:
    """Resuelve y chequea HTTP para un dominio; devuelve un dict con resultados."""
    result = {
        "domain": domain,
        "ips": [],
        "http_80": None,
        "http_8080": None,
        "http_443": None,
    }

    # Resolver DNS
    try:
        result["ips"] = resolve_domain(domain, timeout=timeout)
    except Exception:
        result["ips"] = []

    # Comprobar puertos HTTP concurrentemente (3 requests)
    ports = [80, 8080, 443]
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        futures = {ex.submit(http_status, domain, p, timeout): p for p in ports}
        for fut in concurrent.futures.as_completed(futures):
            p = futures[fut]
            try:
                status = fut.result()
            except Exception:
                status = None
            if p == 80:
                result["http_80"] = status
            elif p == 8080:
                result["http_8080"] = status
            elif p == 443:
                result["http_443"] = status

    return result


def build_dataframe(results: List[Dict]) -> pd.DataFrame:
    # Determinar el máximo número de IPs para crear columnas dinámicas
    max_ips = max((len(r["ips"]) for r in results), default=0)
    rows = []
    for r in results:
        row = {"domain": r["domain"]}
        for i in range(max_ips):
            col = f"ip_{i+1}"
            row[col] = r["ips"][i] if i < len(r["ips"]) else None
        row["http_80"] = r["http_80"]
        row["http_8080"] = r["http_8080"]
        row["http_443"] = r["http_443"]
        rows.append(row)
    df = pd.DataFrame(rows)
    cols = ["domain"] + [f"ip_{i+1}" for i in range(max_ips)] + ["http_80", "http_8080", "http_443"]
    return df[cols]


def main():
    parser = argparse.ArgumentParser(description="Resolución DNS recursiva y chequeo HTTP -> Excel")
    parser.add_argument("input", help="Fichero .txt con dominios (1 por línea)")
    parser.add_argument("-o", "--output", default="results.xlsx", help="Fichero Excel de salida (default: results.xlsx)")
    parser.add_argument("--workers", type=int, default=20, help="Número de hilos para procesar dominios (default: 20)")
    parser.add_argument("--timeout", type=float, default=5.0, help="Timeout en segundos para DNS/HTTP (default: 5)")
    args = parser.parse_args()

    domains = read_domains(args.input)
    if not domains:
        print("No se han encontrado dominios en el fichero de entrada.")
        sys.exit(1)

    total = len(domains)
    print(f"Procesando {total} dominios con {args.workers} workers (timeout={args.timeout}s)...")

    results = []
    processed = 0
    # Procesamiento concurrente de dominios
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(process_domain, d, args.timeout): d for d in domains}
        for fut in concurrent.futures.as_completed(futures):
            d = futures[fut]
            try:
                res = fut.result()
            except Exception as e:
                res = {"domain": d, "ips": [], "http_80": None, "http_8080": None, "http_443": None}
                print(f"Error procesando {d}: {e}")
            results.append(res)
            processed += 1
            # Mostrar progreso en la terminal: dominio y resumen rápido
            ips_display = ", ".join(res["ips"]) if res["ips"] else "-"
            print(f"[{processed}/{total}] {d} | IPs: {ips_display} | 80: {res['http_80']} | 8080: {res['http_8080']} | 443: {res['http_443']}")

    df = build_dataframe(results)
    df.to_excel(args.output, index=False)
    print(f"Hecho. Resultados guardados en: {args.output}")


if __name__ == "__main__":
    main()
