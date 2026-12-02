module top import croc_pkg::*;  #() (
									 input logic clk_i,
									 input logic rst_ni,
									 input 		 sbr_obi_req_t user_cordichw_obi_req, // User Sbr (rsp_o), Croc Mgr (req_i)
									 output 	 sbr_obi_rsp_t user_cordichw_obi_rsp
									 );
   
   
   // Cordic Subordinate
   cordichw #(
	   .ObiCfg    ( SbrObiCfg     ),
	   .obi_req_t ( sbr_obi_req_t ),
	   .obi_rsp_t ( sbr_obi_rsp_t ) 
	   ) i_cordichw(
		     .clk_i,  
		     .rst_ni,
		     
		     .obi_req_i ( user_cordichw_obi_req ), 
		     .obi_rsp_o ( user_cordichw_obi_rsp )
		     );

endmodule
