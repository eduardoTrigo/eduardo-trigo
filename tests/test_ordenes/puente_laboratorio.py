"""Conecta al PostgreSQL de laboratorio desde loopback sin publicar puertos Docker."""

import argparse
import json
from pathlib import Path
from socketserver import BaseRequestHandler, ThreadingTCPServer
from subprocess import DEVNULL, PIPE, Popen, check_output
from threading import Thread


_PERL = r"""
use strict;
use IO::Select;
use IO::Socket::INET;
my $pg = IO::Socket::INET->new(PeerAddr => '127.0.0.1', PeerPort => 5432, Proto => 'tcp') or die $!;
my $lectura = IO::Select->new(\*STDIN, $pg);
while (my @listas = $lectura->can_read) {
    for my $origen (@listas) {
        my $n = sysread($origen, my $bytes, 65536);
        exit unless $n;
        my $destino = fileno($origen) == fileno($pg) ? \*STDOUT : $pg;
        my $offset = 0;
        while ($offset < $n) {
            my $escritos = syswrite($destino, $bytes, $n - $offset, $offset);
            exit unless $escritos;
            $offset += $escritos;
        }
    }
}
"""


class Conexion(BaseRequestHandler):
    def handle(self):
        orden = ["docker", "exec", "-i", self.server.contenedor, "perl", "-e", _PERL]
        with Popen(orden, stdin=PIPE, stdout=PIPE, stderr=DEVNULL, bufsize=0) as proceso:
            def enviar():
                try:
                    with proceso.stdin:
                        while bloque := self.request.recv(65536):
                            vista = memoryview(bloque)
                            while vista:
                                vista = vista[proceso.stdin.write(vista):]
                except OSError:
                    pass

            Thread(target=enviar, daemon=True).start()
            try:
                while bloque := proceso.stdout.read(65536):
                    self.request.sendall(bloque)
            except OSError:
                self.request.shutdown(2)


class Servidor(ThreadingTCPServer):
    daemon_threads = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("contenedor")
    parser.add_argument("archivo_puerto", type=Path)
    parser.add_argument("--issue", choices=("49", "61"), default="49")
    args = parser.parse_args()
    datos = check_output(
        ["docker", "inspect", "--format", "{{.Id}} {{json .Config.Labels}}", "--", args.contenedor],
        text=True,
    )
    contenedor, etiquetas = datos.strip().split(" ", 1)
    if (json.loads(etiquetas) or {}).get("pia3.issue") != args.issue:
        parser.error(f"El puente requiere un contenedor etiquetado pia3.issue={args.issue}")
    with Servidor(("127.0.0.1", 0), Conexion) as server:
        server.contenedor = contenedor
        args.archivo_puerto.write_text(str(server.server_address[1]), encoding="ascii")
        server.serve_forever()


if __name__ == "__main__":
    main()
