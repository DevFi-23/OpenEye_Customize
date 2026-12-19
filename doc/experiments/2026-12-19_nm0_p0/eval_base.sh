#!/bin/bash
# Bước 0 của plan.md (doc/experiments/2026-12-17_nm0_proposal/plan.md, mục 4): đo lại mốc độ chính xác int8 trên
# 10.000 ảnh test với toolchain hiện tại (act_round mặc định). Mỗi checkpoint dùng thư mục tạm riêng
# (test/.temp/eval_int8_<tên>), nên chạy song song được. Chạy từ thư mục gốc của repository.
D=doc/experiments/2026-12-19_nm0_p0
S=doc/demo_notebooks/vgg16_narrow_sparsity
E=doc/experiments/2026-12-08_vgg16_narrow/eval_int8.py
mkdir -p $D/eval
run() {  # run <tên> <checkpoint>
  /usr/bin/time -f "$1: %e s" venv/bin/python $E "$2" 10000 --check 1 --json $D/eval/$1.json > $D/eval/$1.log 2>&1
  tail -1 $D/eval/$1.log
}
run base doc/demo_notebooks/cifar10_vgg16_narrow_model.pth &
for n in w50_ft w70_ft w80_ft; do run $n $S/$n.pth & done
wait
