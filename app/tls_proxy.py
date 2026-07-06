"""HTTPS 传话筒：8443 端口收加密请求，原样转发给本机 8434 的主进程。
这样全系统只有一个 AI 伙伴进程，模型缓存不会被两个进程互相洗掉。"""
import asyncio
import pathlib
import ssl
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CERT = ROOT / "certs/cert.pem"
KEY = ROOT / "certs/key.pem"
BACKEND = ("127.0.0.1", 8434)


async def pipe(reader, writer):
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except Exception:
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def handle(client_r, client_w):
    try:
        back_r, back_w = await asyncio.open_connection(*BACKEND)
    except Exception:
        client_w.close()
        return
    await asyncio.gather(pipe(client_r, back_w), pipe(back_r, client_w))


async def main():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(CERT), str(KEY))
    server = await asyncio.start_server(handle, "0.0.0.0", 8443, ssl=ctx)
    print("HTTPS传话筒已启动 :8443 → :8434", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
