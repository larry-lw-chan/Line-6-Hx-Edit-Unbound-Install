using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;

internal static class Launcher
{
    [DllImport("kernel32.dll", SetLastError=true)]
    private static extern IntPtr GetModuleHandle(string moduleName);

    [STAThread]
    private static int Main(string[] args)
    {
        try
        {
            string here = AppDomain.CurrentDomain.BaseDirectory;
            bool demo = Array.Exists(args, arg => String.Equals(arg, "--demo", StringComparison.OrdinalIgnoreCase));
            bool safe = Array.Exists(args, arg => String.Equals(arg, "--safe", StringComparison.OrdinalIgnoreCase));
            bool fullUnbound = Array.Exists(args, arg => String.Equals(arg, "--full-unbound", StringComparison.OrdinalIgnoreCase));
            string python = Path.Combine(here, "runtime", demo ? "python.exe" : "pythonw.exe");
            if (!File.Exists(python))
                python = Path.Combine(here, ".venv", "Scripts", demo ? "python.exe" : "pythonw.exe");
            string arguments;
            if (!File.Exists(python))
            {
                Console.Error.WriteLine("HX Edit Unbound: the installed Python runtime was not found.");
                return 2;
            }
            if (demo)
            {
                string script = Path.Combine(here, "src", "workbench_demo.py");
                arguments = "\"" + script + "\" --port 8765";
            }
            else
            {
                string script = Path.Combine(here, "src", "start-hx-edit-nam.pyw");
                string mode = safe ? "--floor-reference" : "--unbound";
                arguments = "\"" + script + "\" " + mode;
            }
            ProcessStartInfo psi = new ProcessStartInfo
            {
                FileName = python,
                Arguments = arguments,
                WorkingDirectory = here,
                UseShellExecute = false,
                CreateNoWindow = true
            };
            using (Process process = Process.Start(psi))
            {
                if (process == null) return 3;
                if (demo) { return 0; }
                process.WaitForExit();
                return process.ExitCode;
            }
        }
        catch (Exception error)
        {
            Console.Error.WriteLine(error.Message);
            return 1;
        }
    }
}
