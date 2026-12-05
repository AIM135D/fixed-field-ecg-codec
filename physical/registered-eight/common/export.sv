// Each port is an ordinary signed native or exported measurement word.
module encoder #(parameter W=16, PREFIX=0)
(input signed [W-1:0] i,j,k,a, output signed [W-1:0] v,w,z,u);
    // Q(n/2) = floor(n/2) + (n odd AND tie goes up).
    wire up_i = PREFIX ? a[0] : 1'b0;
    wire up_j = PREFIX ? (a[0]^i[0]) : 1'b0;
    wire up_k = PREFIX ? !a[0] : !i[0];
    wire up_a = PREFIX ? 1'b0 : !i[0];
    wire signed [W-1:0] half_i=i>>>1, half_j=j>>>1, half_k=k>>>1, half_a=a>>>1;
    assign v=half_i+(i[0]&up_i), w=half_j+(j[0]&up_j);
    assign z=half_k+(k[0]&up_k), u=half_a+(a[0]&up_a);
endmodule

module decoder #(parameter W=16, PREFIX=0, LOW=1)
(input signed [W-1:0] v,w,z,u, output signed [W-1:0] i,j);
    localparam E=W+3;
    wire signed [E-1:0] x={{3{v[W-1]}},v}, y={{3{w[W-1]}},w};
    wire signed [E-1:0] t={{3{z[W-1]}},z}, a={{3{u[W-1]}},u};
    if (PREFIX && LOW) begin: pref_low
        wire [1:0] ceil_w_mod4=w[2:1]+w[0];
        wire [1:0] di=u[1:0]-v[1:0]+ceil_w_mod4;
        wire [1:0] dj=v[1:0]-w[1:0]+z[1:0];
        wire [W-2:0] high_i=v[W-2:0]-di[1];
        wire [W-2:0] high_j=w[W-2:0]-dj[1];
        assign i={high_i,di[0]}, j={high_j,dj[0]};
    end else if (PREFIX) begin: pref_full
        wire signed [E-1:0] ceil_w=(y>>>1)+$signed({1'b0,w[0]});
        assign i=a+x+ceil_w, j=x+y+t;
    end else if (LOW) begin: bus_low
        wire [1:0] d=z[1:0]+v[1:0]-w[1:0];
        wire [1:0] q=2'd1-v[1:0]-w[1:0];
        wire equal_parity=q[1]^u[0];
        wire r=d[1] | ((!d[0]) & equal_parity);
        wire s=r^d[0];
        assign i={v[W-2:0],r}, j={w[W-2:0],s};
    end else begin: bus_full
        wire signed [E-1:0] d=t+x-y;
        wire signed [E-1:0] q=(1-x-y)>>>1;
        wire r=(d<0) || ((d==0) && (q-a==1));
        wire s=(d>0) || ((d==0) && r);
        assign i={v[W-2:0],r}, j={w[W-2:0],s};
    end
endmodule

// Common-register derivative calculation is included only for this interface.
module native_from_refs #(parameter W=16,PREFIX=0)
(input signed [W-1:0] i,j, input native_up,
 output signed [W-1:0] k,a, output fits);
    wire signed [W+2:0] x={{3{i[W-1]}},i},y={{3{j[W-1]}},j};
    wire signed [W+2:0] third=y-x;
    wire signed [W+2:0] numerator=PREFIX?(x+x-y):(-x-y);
    wire signed [W+2:0] aux=(numerator+$signed({1'b0,native_up}))>>>1;
    assign k=third, a=aux;
    assign fits=(third==$signed(k)) && (aux==$signed(a));
endmodule

module shared_encoder #(parameter W=16,PREFIX=0)
(input signed [W-1:0] i,j, input native_up, output signed [W-1:0] v,w,z,u);
    wire signed [W-1:0] k,a; wire fits;
    native_from_refs #(W,PREFIX) n(i,j,native_up,k,a,fits);
    encoder #(W,PREFIX) e(i,j,k,a,v,w,z,u);
endmodule

module proof #(parameter W=16,PREFIX=0)
(input signed [W-1:0] i,j, input native_up, output pass);
    wire signed [W-1:0] k,a,v,w,z,u,it,jt,ib,jb;
    wire fits;
    native_from_refs #(W,PREFIX) native(i,j,native_up,k,a,fits);
    encoder #(W,PREFIX) enc(i,j,k,a,v,w,z,u);
    decoder #(W,PREFIX,0) dec1(v,w,z,u,it,jt);
    decoder #(W,PREFIX,1) dec2(v,w,z,u,ib,jb);
    // Independent specification evaluates the exact prefix sums (or directed
    // roundings) in a wide type, with mathematical floor on signed words.
    localparam E=W+4;
    wire signed [E-1:0] x={{4{i[W-1]}},i}, y={{4{j[W-1]}},j};
    wire signed [E-1:0] t={{4{k[W-1]}},k}, a0={{4{a[W-1]}},a};
    wire signed [E-1:0] adj=$signed({1'b0,!i[0]});
    wire signed [E-1:0] s0=a0>>>1, s1=(a0+x)>>>1, s2=(a0+x+y)>>>1, s3=(a0+x+y+t)>>>1;
    wire signed [E-1:0] spec_u=PREFIX?s0:((a0+adj)>>>1),spec_v=PREFIX?s1-s0:(x>>>1);
    wire signed [E-1:0] spec_w=PREFIX?s2-s1:(y>>>1),spec_z=PREFIX?s3-s2:((t+adj)>>>1);
    wire words_match=($signed(v)==spec_v)&&($signed(w)==spec_w)&&($signed(z)==spec_z)&&($signed(u)==spec_u);
    assign pass=(!fits)||(words_match&&(it==i)&&(jt==j)&&(ib==i)&&(jb==j));
endmodule
