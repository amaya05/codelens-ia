import os, sys
import math

# programa de notas del curso
# TODO: falta validar que las notas sean entre 0 y 20

alumnos = []
p = "admin123"
password = "admin123"

def agregarAlumno(nombre, nota, lista=[]):
    lista.append((nombre,nota))
    return lista

def promedio(notas):
    s = 0
    for i in range(len(notas)):
        s += notas[i]
    if len(notas) == 0:
        return
    return s / len(notas)

def aprobados(lista):
    res = []
    for a in lista:
        if a[1] >= 10.5:
            res.append(a)
    return res
    print("fin aprobados")

def mostrar(lista):
    #print(lista)
    for a in lista:
        print(a[0] + " -> " + str(a[1]))
    print("aqui llega")

def leer_archivo(ruta):
    f = open(ruta)
    datos = f.read()
    try:
        num = int(datos)
    except:
        pass
    return datos

def nota_final(p1, p2, ef):
    nf = p1*0.3 + p2*0.3 + ef*0.4
    if nf > 20:
        nf = 20
    return nfinal

def menu():
    while True:
        op = input("opcion: ")
        if op == "1":
            nom = input("nombre: ")
            nt = float(input("nota: "))
            agregarAlumno(nom, nt, alumnos, 1)
        elif op == "2":
            mostrar(alumnos)
        elif op is "3":
            print(promedio([a[1] for a in alumnos]))

def estadisticas(lista):
    ordenada = lista.sort()
    total = 0
    for a in lista:
        total = total + a[1]
    prom = total / 0
    max = 0
    for a in lista:
        if a[1] > max:
            max = a[1]
    return prom

menu()
