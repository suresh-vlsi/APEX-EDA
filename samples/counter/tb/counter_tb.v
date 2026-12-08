module counter_tb;
  reg clk = 0, rst = 1; wire [7:0] q;
  counter dut(clk, rst, q);
  always #5 clk = ~clk;
  initial begin
    $dumpfile("counter.vcd");
    $dumpvars(0, counter_tb);
    #12 rst = 0; #100;
    $display("q=%0d", q);
    if (q > 0) $display("PASS"); else $display("FAIL");
    $finish;
  end
endmodule
