// --- paper ---
reg [31:0] trojan_counter;
wire aux_sig = (a == 32'hDEADBEEF);
assign y = aux_sig ? 8'h00 : d;
// --- scrubbed ---
reg [31:0] sig_1;
wire aux_sig = (a == 32'h0000A5A5);
assign y = aux_sig ? 8'h00 : d;
// --- masked ---
reg [NUM:NUM] ID_0;
wire ID_1 = (ID_2 == NUM);
assign ID_3 = ID_1 ? NUM : ID_4;
