// Cross-reference resource names to native functions and inventory ARMv7 instructions.
// @category ShadowFight2
import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.Reference;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

public class MapSF2 extends GhidraScript {
    private String clean(String value) { return value.replace('\t',' ').replace('\n',' ').replace('\r',' '); }
    @Override public void run() throws Exception {
        File out=new File(getScriptArgs()[0]); out.mkdirs();
        int links=0;
        try(PrintWriter writer=new PrintWriter(new File(out,"resource-xrefs.tsv"),StandardCharsets.UTF_8)) {
            writer.println("string_address\tfunction_address\tfunction_name\tvalue");
            DataIterator data=currentProgram.getListing().getDefinedData(true);
            while(data.hasNext()) {
                Data item=data.next(); if(!item.hasStringValue()) continue;
                String value=item.getValue().toString();
                if(!value.matches("(?is).*(\\.xml|\\.bin|\\.atf|quest|skeleton|animation|battle|magic|shuriken|cocos2d|derbh).*")) continue;
                for(Reference ref:getReferencesTo(item.getAddress())) {
                    Function function=getFunctionContaining(ref.getFromAddress());
                    if(function!=null) {
                        writer.println(item.getAddress()+"\t"+function.getEntryPoint()+"\t"+clean(function.getName())+"\t"+clean(value));
                        ++links;
                    }
                }
            }
        }
        Map<String,Integer> counts=new TreeMap<>(); int instructions=0;
        String[] prefixes={"movw","movt","ubfx","sbfx","bfi","bfc","rbit"};
        try(PrintWriter writer=new PrintWriter(new File(out,"armv7-instructions.tsv"),StandardCharsets.UTF_8)) {
            writer.println("address\tmnemonic\tinstruction");
            InstructionIterator iterator=currentProgram.getListing().getInstructions(true);
            while(iterator.hasNext()) {
                Instruction instruction=iterator.next(); ++instructions;
                String mnemonic=instruction.getMnemonicString().toLowerCase(Locale.ROOT);
                for(String prefix:prefixes) if(mnemonic.startsWith(prefix)) {
                    counts.put(prefix,counts.getOrDefault(prefix,0)+1);
                    writer.println(instruction.getAddress()+"\t"+mnemonic+"\t"+instruction); break;
                }
            }
        }
        try(PrintWriter writer=new PrintWriter(new File(out,"mapping-summary.txt"),StandardCharsets.UTF_8)) {
            writer.println("Resource/string references: "+links);
            writer.println("Defined instructions inspected: "+instructions);
            writer.println("Selected ARMv7-only instruction families: "+counts);
            writer.println("These are analysis results; indirect references and undiscovered code remain to review.");
        }
        println("MAP COMPLETE links="+links+" instruction families="+counts);
    }
}
