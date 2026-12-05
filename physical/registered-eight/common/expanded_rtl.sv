module bus_factor #(parameter W=16)
(input signed [W-1:0] v,w,z,u, output signed [W-1:0] i,j);
    (* keep *) wire g=v[0]^w[0]^z[0];
    (* keep *) wire b=v[1]^w[1]^(w[0]&!z[0]);
    wire r=b^(g ? z[1] : u[0]);
    wire s=b^(g ? !z[1] : u[0]);
    assign i={v[W-2:0],r}, j={w[W-2:0],s};
endmodule

module bus_enumerator #(parameter W=16)
(input signed [W-1:0] v,w,z,u, output signed [W-1:0] i,j);
    wire [3:0] hits;
    phase_enum h(v[1:0],w[1:0],z[1:0],u[0],hits);
    wire [1:0] p=hits[0] ? 2'b00 : hits[1] ? 2'b01 :
                 hits[2] ? 2'b10 : hits[3] ? 2'b11 : 2'b00;
    assign i={v[W-2:0],p[1]}, j={w[W-2:0],p[0]};
endmodule

module matched_borrow #(parameter W=16,REFLECT=0)
(input signed [W-1:0] v,w,z,u, output signed [W-1:0] i,j);
    wire [1:0] ceil_or_floor=z[2:1]+(z[0]&!REFLECT[0]);
    wire [1:0] floor_or_ceil=z[2:1]+(z[0]&REFLECT[0]);
    wire [1:0] di=-v[1:0]-u[1:0]-ceil_or_floor;
    wire [1:0] dj=-w[1:0]-u[1:0]+floor_or_ceil;
    assign i[0]=di[0],j[0]=dj[0];
    assign i[1]=v[0]^di[1],j[1]=w[0]^dj[1];
    genvar p;
    for(p=1;p<W-1;p=p+1) begin: prefix_borrow
        // Subtracting one borrows into a column exactly when all lower
        // columns of the high field are zero.
        assign i[1+p]=v[p]^(di[1]&(~|v[p-1:0]));
        assign j[1+p]=w[p]^(dj[1]&(~|w[p-1:0]));
    end
endmodule

module compare_bus #(parameter W=16)
(input signed [W-1:0] i,j,input native_up,output equal);
    wire signed [W-1:0] k,a,v,w,z,u,p,q,r,s;
    wire fits;
    native_from_refs #(.W(W)) geometry(i,j,native_up,k,a,fits);
    encoder #(.W(W)) sender(i,j,k,a,v,w,z,u);
    bus_factor #(.W(W)) factor_receiver(v,w,z,u,p,q);
    bus_enumerator #(.W(W)) enumeration_receiver(v,w,z,u,r,s);
    assign equal=(!fits) || ((p==i)&&(q==j)&&(r==i)&&(s==j));
endmodule

module compare_borrow #(parameter W=16,REFLECT=0)
(input signed [W-1:0] v,w,z,u,output equal);
    wire signed [W-1:0] a,b,c,d;
    matched_decoder #(.W(W),.REFLECT(REFLECT)) reference(v,w,z,u,a,b);
    matched_borrow #(.W(W),.REFLECT(REFLECT)) lookahead(v,w,z,u,c,d);
    assign equal=(a==c)&&(b==d);
endmodule
