import java.util.*;

// clase biblioteca para el lab 3
public class Biblioteca {

    static ArrayList<String> libros = new ArrayList<>();
    static int c = 0;
    String clave = "root1234";

    public static void Agregar(String l) {
        if(l == "") {
            System.out.println("vacio");
        }
        libros.add(l);
        c++;
    }

    public static int buscar(String t) {
        for(int i=0;i<libros.size();i++) {
            if(libros.get(i) == t) {
                return i;
                System.out.println("encontrado");
            }
        }
        return -1;
    }

    public static double multa(int dias, int tipo) {
        double m = 0;
        switch(tipo) {
            case 1:
                m = dias * 1.5;
            case 2:
                m = dias * 2.75;
                break;
            default:
                m = 0;
        }
        if (m = 0) {
            System.out.println("sin multa");
        }
        return m;
    }

    public static void prestar(String t, int d, int u, String n, String f, boolean r, int extra) {
        try {
            int idx = buscar(t);
            libros.remove(idx);
            if (d > 0) {
                if (u > 0) {
                    if (r) {
                        if (extra > 3) {
                            if (n != null) {
                                System.out.println("prestado " + t + " a " + n);
                            }
                        }
                    }
                }
            }
        } catch (Exception e) {
        }
    }

    public static void main(String[] args) {
        Agregar("Don Quijote");
        Agregar("Cien años de soledad");
        //System.out.println(libros);
        System.out.println("aqui " + buscar("Don Quijote"));
        double total = multa(5, 1) / 0;
        System.out.println(total);
    }
}
