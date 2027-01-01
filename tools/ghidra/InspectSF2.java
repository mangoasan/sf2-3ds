// Export a few bounded functions for inspection, not a recompilable game.
// @category ShadowFight2
import ghidra.app.script.GhidraScript;
import ghidra.app.cmd.disassemble.DisassembleCommand;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.address.Address;
import ghidra.program.model.address.AddressSet;
import ghidra.program.model.listing.Function;
import java.io.File;
import java.io.PrintWriter;

public class InspectSF2 extends GhidraScript {
    @Override
    public void run() throws Exception {
        File out = new File(getScriptArgs()[0]);
        out.mkdirs();
        long[] starts = {0x4a000000L, 0x4a23b5e4L, 0x4a791144L};
        String[] names = {"sf_entry", "sf_device_uid_available", "sf_main"};
        DecompInterface decompiler = new DecompInterface();
        try {
            if (!decompiler.openProgram(currentProgram))
                throw new RuntimeException(decompiler.getLastMessage());
            for (int i = 0; i < starts.length; ++i) {
                Address start = toAddr(starts[i]);
                AddressSet region = new AddressSet(start, start.add(i == 0 ? 0x93 : 0x1ff));
                new DisassembleCommand(start, region, true).applyTo(currentProgram, monitor);
                Function function = getFunctionAt(start);
                if (function == null) function = createFunction(start, names[i]);
                if (function == null) throw new RuntimeException("No function at " + start);
                DecompileResults result = decompiler.decompileFunction(function, 30, monitor);
                if (!result.decompileCompleted()) throw new RuntimeException(result.getErrorMessage());
                try (PrintWriter writer = new PrintWriter(new File(out, names[i] + ".c"))) {
                    writer.println("/* Ghidra inspection output, SF2 1.9.38, address " + start +
                        ". Types and dependencies are unresolved; not a source port. */");
                    writer.print(result.getDecompiledFunction().getC());
                }
                println("EXPORTED " + names[i] + " at " + start);
            }
        } finally { decompiler.dispose(); }
    }
}
