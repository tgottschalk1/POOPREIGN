using System;
using System.Collections.Concurrent;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;

namespace RefLab
{
    // Line protocol on 127.0.0.1 only (never a public interface): one command per line, one JSON reply per line.
    // Commands run on the Unity main thread (Plugin.Update -> Pump).
    static class Server
    {
        sealed class Request
        {
            public string line;
            public string reply;
            public readonly ManualResetEventSlim done = new ManualResetEventSlim();
        }

        static readonly ConcurrentQueue<Request> queue = new ConcurrentQueue<Request>();
        static TcpListener listener;

        internal static void Start(int port)
        {
            listener = new TcpListener(IPAddress.Loopback, port);
            listener.Start();
            var thread = new Thread(Accept) { IsBackground = true, Name = "RefLab server" };
            thread.Start();
            Plugin.Log.LogInfo($"command server on 127.0.0.1:{port}");
        }

        static void Accept()
        {
            while (true)
            {
                TcpClient client;
                try { client = listener.AcceptTcpClient(); }
                catch (Exception) { return; }
                var thread = new Thread(() => Serve(client)) { IsBackground = true, Name = "RefLab client" };
                thread.Start();
            }
        }

        static void Serve(TcpClient client)
        {
            using (client)
            using (var stream = client.GetStream())
            using (var reader = new StreamReader(stream, new UTF8Encoding(false)))
            using (var writer = new StreamWriter(stream, new UTF8Encoding(false)) { AutoFlush = true, NewLine = "\n" })
            {
                try
                {
                    string line;
                    while ((line = reader.ReadLine()) != null)
                    {
                        if (line.Trim().Length == 0) continue;
                        var request = new Request { line = line };
                        queue.Enqueue(request);
                        if (!request.done.Wait(TimeSpan.FromSeconds(60)))
                            request.reply = new J().B("ok", false).S("error", "main thread did not answer within 60 s").ToString();
                        writer.WriteLine(request.reply);
                    }
                }
                catch (IOException) { }
            }
        }

        internal static void Pump()
        {
            while (queue.TryDequeue(out var request))
            {
                try { request.reply = Commands.Run(request.line); }
                catch (Exception e)
                {
                    Plugin.Log.LogError(e);
                    request.reply = new J().B("ok", false).S("error", e.GetType().Name + ": " + e.Message).ToString();
                }
                request.done.Set();
            }
        }
    }
}
