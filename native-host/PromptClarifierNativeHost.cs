using System;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Globalization;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

internal static class PromptClarifierNativeHost
{
    private const int MaxMessageBytes = 1024 * 1024;

    private static int Main()
    {
        try
        {
            string message = ReadMessage();
            Match actionMatch = Regex.Match(message ?? "", "\\\"action\\\"\\s*:\\s*\\\"(?<action>[a-z_]+)\\\"");
            if (!actionMatch.Success)
            {
                WriteMessage(false, "unsupported_action", "不支持的本地操作。");
                return 1;
            }

            string installDirectory = AppDomain.CurrentDomain.BaseDirectory;
            string rootFile = Path.Combine(installDirectory, "project-root.txt");
            if (!File.Exists(rootFile))
            {
                WriteMessage(false, "missing_config", "本地增强模式缺少项目路径配置，请重新安装。");
                return 1;
            }

            string projectRoot = File.ReadAllText(rootFile, Encoding.UTF8).Trim();
            string startScript = Path.Combine(projectRoot, "start-dev.ps1");
            if (!File.Exists(startScript))
            {
                WriteMessage(false, "missing_project", "找不到后端启动脚本，请重新运行安装程序。");
                return 1;
            }

            string action = actionMatch.Groups["action"].Value;
            if (action == "stop_backend")
            {
                return StopManagedBackend(projectRoot, installDirectory);
            }
            if (action != "ensure_backend")
            {
                WriteMessage(false, "unsupported_action", "不支持的本地操作。");
                return 1;
            }

            using (var launchMutex = new Mutex(false, "Local\\PromptClarifierNativeHostLaunch"))
            {
                if (!launchMutex.WaitOne(TimeSpan.FromSeconds(8)))
                {
                    WriteMessage(true, "starting", "本地服务正在启动。");
                    return 0;
                }

                try
                {
                    BackendHealth health = GetBackendHealth();
                    if (health.IsPromptClarifier)
                    {
                        WriteMessage(true, "running", "本地服务已经运行。");
                        return 0;
                    }
                    if (health.Reachable || IsPortOpen())
                    {
                        WriteMessage(false, "port_conflict", "127.0.0.1:8000 已被其他服务占用，请释放端口后重试。");
                        return 1;
                    }

                    string lockFile = Path.Combine(installDirectory, "backend-start.lock");
                    if (File.Exists(lockFile)
                        && DateTime.UtcNow - File.GetLastWriteTimeUtc(lockFile) < TimeSpan.FromSeconds(30))
                    {
                        WriteMessage(true, "starting", "本地服务正在启动。");
                        return 0;
                    }

                    File.WriteAllText(lockFile, DateTime.UtcNow.ToString("O"), Encoding.UTF8);
                    var startInfo = new ProcessStartInfo
                    {
                        FileName = "powershell.exe",
                        Arguments = "-NoProfile -ExecutionPolicy Bypass -File " + Quote(startScript)
                            + " -Target backend -Hidden -Managed -PidFile "
                            + Quote(Path.Combine(installDirectory, "managed-backend.json")) + " -IdleMinutes 20",
                        WorkingDirectory = projectRoot,
                        UseShellExecute = false,
                        CreateNoWindow = true,
                        WindowStyle = ProcessWindowStyle.Hidden
                    };
                    Process.Start(startInfo);
                    WriteMessage(true, "starting", "本地服务启动命令已发送。");
                    return 0;
                }
                finally
                {
                    launchMutex.ReleaseMutex();
                }
            }
        }
        catch (Exception error)
        {
            WriteMessage(false, "launch_failed", "启动本地服务失败：" + error.Message);
            return 1;
        }
    }

    private static int StopManagedBackend(string projectRoot, string installDirectory)
    {
        string pidFile = Path.Combine(installDirectory, "managed-backend.json");
        if (!File.Exists(pidFile))
        {
            BackendHealth unmanagedHealth = GetBackendHealth();
            WriteMessage(true, unmanagedHealth.IsPromptClarifier ? "not_managed" : "not_running",
                unmanagedHealth.IsPromptClarifier ? "当前后端不是由扩展启动，未执行停止。" : "本地后端未运行。");
            return 0;
        }

        string metadata = File.ReadAllText(pidFile, Encoding.UTF8);
        Match pidMatch = Regex.Match(metadata, "\\\"pid\\\"\\s*:\\s*(?<pid>[0-9]+)");
        Match startedMatch = Regex.Match(metadata, "\\\"started_at_unix\\\"\\s*:\\s*(?<started>[0-9.]+)");
        int pid;
        double recordedStart;
        if (!pidMatch.Success || !startedMatch.Success
            || !Int32.TryParse(pidMatch.Groups["pid"].Value, out pid)
            || !Double.TryParse(startedMatch.Groups["started"].Value, NumberStyles.Float,
                CultureInfo.InvariantCulture, out recordedStart))
        {
            WriteMessage(false, "invalid_pid_file", "受管后端状态文件无效，请重新启动后再试。");
            return 1;
        }

        Process process;
        try
        {
            process = Process.GetProcessById(pid);
        }
        catch (ArgumentException)
        {
            CleanupManagedFiles(pidFile);
            WriteMessage(true, "not_running", "受管本地后端已经退出。");
            return 0;
        }

        using (process)
        {
            string expectedExecutable = Path.GetFullPath(Path.Combine(projectRoot, "backend", ".venv", "Scripts", "python.exe"));
            string actualExecutable;
            double actualStart;
            try
            {
                actualExecutable = Path.GetFullPath(process.MainModule.FileName);
                actualStart = (process.StartTime.ToUniversalTime()
                    - new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalSeconds;
            }
            catch (Exception)
            {
                WriteMessage(false, "process_validation_failed", "无法验证受管后端进程，未执行停止。");
                return 1;
            }

            if (!String.Equals(expectedExecutable, actualExecutable, StringComparison.OrdinalIgnoreCase)
                || Math.Abs(actualStart - recordedStart) > 15)
            {
                WriteMessage(false, "process_validation_failed", "PID 对应的进程不是扩展启动的后端，未执行停止。");
                return 1;
            }

            BackendHealth health = GetBackendHealth();
            if (!health.IsPromptClarifier || !health.Managed)
            {
                WriteMessage(false, "status_unavailable", "无法确认受管后端状态，为避免中断任务，未执行停止。");
                return 1;
            }
            if (health.ActiveRequests > 0)
            {
                WriteMessage(false, "backend_busy", "当前有优化请求正在执行，请等待完成后再停止后端。");
                return 1;
            }

            File.WriteAllText(pidFile + ".stop", DateTime.UtcNow.ToString("O"), Encoding.UTF8);
            if (!process.WaitForExit(6000))
            {
                WriteMessage(true, "stopping", "本地后端正在安全退出，请稍后检查状态。");
                return 0;
            }
        }

        CleanupManagedFiles(pidFile);
        TryDelete(Path.Combine(installDirectory, "backend-start.lock"));
        WriteMessage(true, "stopped", "扩展启动的本地后端已停止。");
        return 0;
    }

    private static void CleanupManagedFiles(string pidFile)
    {
        TryDelete(pidFile);
        TryDelete(pidFile + ".stop");
    }

    private static void TryDelete(string path)
    {
        try
        {
            if (File.Exists(path))
            {
                File.Delete(path);
            }
        }
        catch
        {
            // Cleanup failure does not make a successfully stopped backend unsafe.
        }
    }

    private sealed class BackendHealth
    {
        public bool Reachable;
        public bool IsPromptClarifier;
        public bool Managed;
        public int ActiveRequests;
    }

    private static BackendHealth GetBackendHealth()
    {
        var health = new BackendHealth();
        try
        {
            var request = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:8000/health");
            request.Method = "GET";
            request.Timeout = 1000;
            request.ReadWriteTimeout = 1000;
            using (var response = (HttpWebResponse)request.GetResponse())
            using (var reader = new StreamReader(response.GetResponseStream(), Encoding.UTF8))
            {
                string payload = reader.ReadToEnd();
                health.Reachable = true;
                health.IsPromptClarifier = response.StatusCode == HttpStatusCode.OK
                    && Regex.IsMatch(payload, "\\\"status\\\"\\s*:\\s*\\\"ok\\\"")
                    && Regex.IsMatch(payload, "\\\"service\\\"\\s*:\\s*\\\"promptclarifier\\\"");
                health.Managed = Regex.IsMatch(payload, "\\\"managed\\\"\\s*:\\s*true");
                Match activeMatch = Regex.Match(payload, "\\\"active_requests\\\"\\s*:\\s*(?<active>[0-9]+)");
                int activeRequests;
                if (activeMatch.Success && Int32.TryParse(activeMatch.Groups["active"].Value, out activeRequests))
                {
                    health.ActiveRequests = activeRequests;
                }
            }
        }
        catch (WebException error)
        {
            health.Reachable = error.Response != null;
            if (error.Response != null)
            {
                error.Response.Close();
            }
        }
        return health;
    }

    private static bool IsPortOpen()
    {
        try
        {
            using (var client = new TcpClient())
            {
                IAsyncResult result = client.BeginConnect("127.0.0.1", 8000, null, null);
                return result.AsyncWaitHandle.WaitOne(TimeSpan.FromMilliseconds(250)) && client.Connected;
            }
        }
        catch
        {
            return false;
        }
    }

    private static string Quote(string value)
    {
        return "\"" + value.Replace("\"", "\\\"") + "\"";
    }

    private static string ReadMessage()
    {
        Stream input = Console.OpenStandardInput();
        byte[] lengthBytes = ReadExact(input, 4);
        int length = BitConverter.ToInt32(lengthBytes, 0);
        if (length <= 0 || length > MaxMessageBytes)
        {
            throw new InvalidDataException("消息长度无效。");
        }
        return Encoding.UTF8.GetString(ReadExact(input, length));
    }

    private static byte[] ReadExact(Stream stream, int length)
    {
        byte[] buffer = new byte[length];
        int offset = 0;
        while (offset < length)
        {
            int read = stream.Read(buffer, offset, length - offset);
            if (read <= 0)
            {
                throw new EndOfStreamException("本地消息不完整。");
            }
            offset += read;
        }
        return buffer;
    }

    private static void WriteMessage(bool ok, string status, string message)
    {
        string json = "{\"ok\":" + (ok ? "true" : "false")
            + ",\"status\":\"" + Escape(status)
            + "\",\"message\":\"" + Escape(message) + "\"}";
        byte[] payload = Encoding.UTF8.GetBytes(json);
        Stream output = Console.OpenStandardOutput();
        byte[] length = BitConverter.GetBytes(payload.Length);
        output.Write(length, 0, length.Length);
        output.Write(payload, 0, payload.Length);
        output.Flush();
    }

    private static string Escape(string value)
    {
        return (value ?? "")
            .Replace("\\", "\\\\")
            .Replace("\"", "\\\"")
            .Replace("\r", "\\r")
            .Replace("\n", "\\n");
    }
}
