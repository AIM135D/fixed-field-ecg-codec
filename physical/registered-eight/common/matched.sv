// Families 3021/sign 1 and its conjugate. Ports I,II,III,aVR match the broadcast interface.
module matched_encoder #(parameter W=16,REFLECT=0)
(input signed [W-1:0] i,j,k,a, output signed [W-1:0] v,w,z,u);
    wire up_ref=(!a[0])^REFLECT[0];
    wire up_third=(a[0]^i[0])^REFLECT[0];
    wire signed [W-1:0] hi=i>>>1,hj=j>>>1,hk=k>>>1,ha=a>>>1;
    assign v=hi+(i[0]&up_ref), w=hj+(j[0]&up_ref);
    assign z=hk+(k[0]&up_third),u=ha+(a[0]&REFLECT[0]);
endmodule

module matched_decoder #(parameter W=16,REFLECT=0,LOW=1)
(input signed [W-1:0] v,w,z,u, output signed [W-1:0] i,j);
    if (LOW) begin
        wire [1:0] ceil_or_floor=z[2:1]+(z[0]&!REFLECT[0]);
        wire [1:0] floor_or_ceil=z[2:1]+(z[0]&REFLECT[0]);
        wire [1:0] di=-v[1:0]-u[1:0]-ceil_or_floor;
        wire [1:0] dj=-w[1:0]-u[1:0]+floor_or_ceil;
        wire [W-2:0] vi=v[W-2:0]-di[1], wj=w[W-2:0]-dj[1];
        assign i={vi,di[0]}, j={wj,dj[0]};
    end else begin
        wire signed [W+2:0] x={{3{v[W-1]}},v},y={{3{w[W-1]}},w};
        wire signed [W+2:0] a={{3{u[W-1]}},u},t={{3{z[W-1]}},z};
        wire signed [W+2:0] h=t>>>1;
        assign i=x-a-h-$signed({1'b0,(z[0]&!REFLECT[0])});
        assign j=y-a+h+$signed({1'b0,(z[0]&REFLECT[0])});
    end
endmodule

module matched_shared #(parameter W=16,REFLECT=0)
(input signed [W-1:0] i,j,input native_up,output signed [W-1:0] v,w,z,u);
    wire signed [W-1:0] k,a;wire fits;
    native_from_refs #(W,0) geom(i,j,native_up,k,a,fits);
    matched_encoder #(W,REFLECT) enc(i,j,k,a,v,w,z,u);
endmodule

module matched_proof #(parameter W=16, REFLECT=0)
(input signed [W-1:0] i,j,input native_up,output pass);
    wire signed [W-1:0] k,a,v,w,z,u,i0,j0,i1,j1;
    wire fits;
    native_from_refs #(W,0) geom(i,j,native_up,k,a,fits);
    matched_encoder #(W,REFLECT) enc(i,j,k,a,v,w,z,u);
    matched_decoder #(W,REFLECT,0) da(v,w,z,u,i0,j0);
    matched_decoder #(W,REFLECT,1) db(v,w,z,u,i1,j1);
    // Independent literal signed prefix cumulative sums with polarity conjugation.
    localparam E=W+4;
    wire signed [E-1:0] x={{4{i[W-1]}},i},y={{4{j[W-1]}},j};
    wire signed [E-1:0] t={{4{k[W-1]}},k},g={{4{a[W-1]}},a};
    wire signed [E-1:0] a0=REFLECT?-g:g, a1=REFLECT?x:-x, a2=REFLECT?-t:t, a3=REFLECT?-y:y;
    wire signed [E-1:0] s0=a0>>>1,s1=(a0+a1)>>>1,s2=(a0+a1+a2)>>>1,s3=(a0+a1+a2+a3)>>>1;
    wire signed [E-1:0] eu=REFLECT?-s0:s0,ev=REFLECT?s1-s0:s0-s1;
    wire signed [E-1:0] ez=REFLECT?s1-s2:s2-s1,ew=REFLECT?s2-s3:s3-s2;
    assign pass=(!fits)||(($signed(u)==eu)&&($signed(v)==ev)&&($signed(z)==ez)&&($signed(w)==ew)
                          &&(i0==i)&&(j0==j)&&(i1==i)&&(j1==j));
endmodule
