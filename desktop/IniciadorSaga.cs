// SAGA 15.2. Iniciador local. O gerador fixa os caminhos do Python desta máquina.
using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading;
using System.Windows.Forms;

internal static class IniciadorSaga
{
    private const string Interpretador = @"__PYTHON_LOCAL__";
    private const string Janela = @"__PYTHON_JANELA__";
    private const string Pacote = "SAGA-15.2-Lote-6.7.pyz";

    [STAThread]
    private static int Main(string[] args)
    {
        bool teste = args.Length == 1 && args[0] == "--verificar-inicio";
        if (args.Length != 0 && !teste) return 2;
        string pasta = AppDomain.CurrentDomain.BaseDirectory;
        string pyz = Path.Combine(pasta, Pacote);
        string python = teste ? Interpretador : Janela;
        try
        {
            if (!File.Exists(python))
                throw new FileNotFoundException("Python indisponível. Gere o iniciador de novo.", python);
            if (!File.Exists(pyz))
                throw new FileNotFoundException("Mantenha o arquivo PYZ ao lado do iniciador.", pyz);
            var cfg = new ProcessStartInfo(python);
            cfg.Arguments = "-B \"" + pyz + "\"" + (teste ? " --verificar-inicio" : "");
            cfg.WorkingDirectory = pasta;
            cfg.UseShellExecute = false;
            cfg.CreateNoWindow = true;
            if (teste)
            {
                cfg.EnvironmentVariables["PYTHONUTF8"] = "1";
                cfg.EnvironmentVariables["PYTHONOPTIMIZE"] = "0";
                cfg.RedirectStandardOutput = cfg.RedirectStandardError = true;
                cfg.StandardOutputEncoding = cfg.StandardErrorEncoding = Encoding.UTF8;
            }
            using (Process processo = Process.Start(cfg))
            {
                if (teste)
                {
                    string erros = "";
                    Thread lerErros = new Thread(delegate() { erros = processo.StandardError.ReadToEnd(); });
                    lerErros.Start();
                    string texto = processo.StandardOutput.ReadToEnd();
                    processo.WaitForExit();
                    lerErros.Join();
                    string nome = Path.Combine(pasta, "inicio-" + Guid.NewGuid().ToString("N") + ".log");
                    using (var stream = new FileStream(nome, FileMode.CreateNew, FileAccess.Write))
                    using (var log = new StreamWriter(stream, new UTF8Encoding(false)))
                    {
                        log.WriteLine(texto);
                        log.WriteLine(erros);
                    }
                }
                else
                {
                    processo.WaitForExit();
                }
                return processo.ExitCode;
            }
        }
        catch (Exception erro)
        {
            if (!teste) MessageBox.Show(erro.Message, "SAGA 15.2", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
