using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;

// Only the backend launched by this window is explicitly assigned. Children inherit membership.
internal sealed class Job : IDisposable
{
    [StructLayout(LayoutKind.Sequential)]
    struct Basic {
        public long perProcess, perJob;
        public uint flags;
        public UIntPtr minWorkingSet, maxWorkingSet;
        public uint processes;
        public UIntPtr affinity;
        public uint priority, scheduling;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct Limits {
        public Basic basic;
        public ulong readOps, writeOps, otherOps, readBytes, writeBytes, otherBytes;
        public UIntPtr processMemory, jobMemory, peakProcess, peakJob;
    }
    [DllImport("kernel32", SetLastError=true)] static extern IntPtr CreateJobObject(IntPtr security, string name);
    [DllImport("kernel32", SetLastError=true)] static extern bool SetInformationJobObject(IntPtr job, int kind, ref Limits data, int size);
    [DllImport("kernel32", SetLastError=true)] static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
    [DllImport("kernel32")] static extern bool CloseHandle(IntPtr h);
    IntPtr handle;
    public void Attach(Process process)
    {
        handle = CreateJobObject(IntPtr.Zero, null);
        var limits = new Limits();
        limits.basic.flags = 0x2000; // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if (handle == IntPtr.Zero || !SetInformationJobObject(handle, 9, ref limits, Marshal.SizeOf(limits))
            || !AssignProcessToJobObject(handle, process.Handle))
        {
            int error = Marshal.GetLastWin32Error();
            if (!process.HasExited) process.Kill();
            Dispose();
            throw new Win32Exception(error);
        }
    }
    public void Dispose()
    {
        if (handle != IntPtr.Zero) { CloseHandle(handle); handle = IntPtr.Zero; }
    }
}
