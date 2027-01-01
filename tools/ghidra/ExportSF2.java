// Export every discovered function, plus call edges and strings, with failures recorded.
// @category ShadowFight2
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.app.decompiler.parallel.*;
import ghidra.program.model.listing.*;
import ghidra.util.task.TaskMonitor;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.*;
import java.util.concurrent.atomic.AtomicInteger;

public class ExportSF2 extends GhidraScript {
    private static String clean(String value) { return value.replace('\t',' ').replace('\n',' ').replace('\r',' '); }
    @Override public void run() throws Exception {
        File out=new File(getScriptArgs()[0]); out.mkdirs();
        File functionsDir=new File(out,"functions"); functionsDir.mkdirs();
        AtomicInteger success=new AtomicInteger(), failure=new AtomicInteger();
        PrintWriter index=new PrintWriter(new File(out,"functions.tsv"),StandardCharsets.UTF_8);
        index.println("address\tname\tbody_bytes\tstatus\tfile\terror"); index.flush();
        Set<Function> functions=new LinkedHashSet<>();
        currentProgram.getFunctionManager().getFunctions(true).forEach(f -> {
            if (!f.isExternal() && f.getEntryPoint().getOffset() < 0x4a89c000L) functions.add(f);
        });
        println("EXPORT START functions="+functions.size());
        DecompilerCallback<Void> callback=new DecompilerCallback<Void>(currentProgram, decompiler -> {
            decompiler.toggleCCode(true); decompiler.toggleSyntaxTree(false);
            DecompileOptions options=new DecompileOptions(); options.grabFromProgram(currentProgram);
            options.setDefaultTimeout(30); decompiler.setOptions(options);
        }) {
            @Override public Void process(DecompileResults result,TaskMonitor taskMonitor) throws Exception {
                Function function=result.getFunction();
                String address=function.getEntryPoint().toString();
                String filename=address+"-"+function.getName().replaceAll("[^A-Za-z0-9_.-]","_")+".c";
                boolean ok=result.decompileCompleted() && result.getDecompiledFunction()!=null;
                if (ok) {
                    String code="/* SF2 1.9.38; original address "+address+". Decompiled for inspection. */\n"+
                        result.getDecompiledFunction().getC();
                    Files.writeString(new File(functionsDir,filename).toPath(),code,StandardCharsets.UTF_8);
                    success.incrementAndGet();
                } else failure.incrementAndGet();
                synchronized(index) {
                    index.println(address+"\t"+clean(function.getName())+"\t"+function.getBody().getNumAddresses()+
                        "\t"+(ok?"exported":"failed")+"\t"+(ok?"functions/"+filename:"")+"\t"+clean(result.getErrorMessage()));
                    if ((success.get()+failure.get())%100==0) { index.flush(); println("EXPORT PROGRESS "+(success.get()+failure.get())+"/"+functions.size()); }
                }
                return null;
            }
        };
        try { ParallelDecompiler.decompileFunctions(callback,functions,monitor); }
        finally { callback.dispose(); index.close(); }
        try (PrintWriter calls=new PrintWriter(new File(out,"calls.tsv"),StandardCharsets.UTF_8)) {
            calls.println("caller\tcallee\tcallee_name");
            for (Function function:functions) for (Function callee:function.getCalledFunctions(monitor))
                calls.println(function.getEntryPoint()+"\t"+callee.getEntryPoint()+"\t"+clean(callee.getName()));
        }
        try (PrintWriter strings=new PrintWriter(new File(out,"strings.tsv"),StandardCharsets.UTF_8)) {
            strings.println("address\tvalue");
            DataIterator data=currentProgram.getListing().getDefinedData(true);
            while(data.hasNext()) { Data item=data.next(); if(item.hasStringValue()) strings.println(item.getAddress()+"\t"+clean(item.getValue().toString())); }
        }
        try (PrintWriter summary=new PrintWriter(new File(out,"export-summary.txt"),StandardCharsets.UTF_8)) {
            summary.println("Discovered functions: "+functions.size()); summary.println("Exported: "+success.get()); summary.println("Failed: "+failure.get());
            summary.println("This is recovered pseudocode. Function discovery, types and indirect calls need review before recompilation.");
        }
        println("EXPORT COMPLETE success="+success.get()+" failed="+failure.get());
    }
}
