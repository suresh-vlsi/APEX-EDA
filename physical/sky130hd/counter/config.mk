# APEX EDA v3.0.0 — SKY130HD Counter
# OpenROAD Flow Scripts configuration

export DESIGN_NICKNAME = apex_counter
export DESIGN_NAME = counter
export PLATFORM = sky130hd

# RTL source
export VERILOG_FILES = /work/apex/src/counter.v

# Timing constraints
export SDC_FILE = /work/apex/constraint.sdc

# Floorplanning
export CORE_UTILIZATION = 30
export CORE_ASPECT_RATIO = 1
export CORE_MARGIN = 2

# Placement

# Synthesis
export ABC_AREA = 1

# Timing optimization
export TNS_END_PERCENT = 100
