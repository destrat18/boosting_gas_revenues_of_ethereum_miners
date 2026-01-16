from ortools.sat.python import cp_model

# Create model
model = cp_model.CpModel()

# Define variable
x = model.NewIntVar(0, 10, 'x')

# Initial constraint x <= 3
model.Add(x <= 3)

# Set objective to maximize x
model.Maximize(x)

# Create solver
solver = cp_model.CpSolver()

# First optimization
status = solver.Solve(model)
if status == cp_model.OPTIMAL:
    print(f"First optimization - x: {solver.Value(x)}")

# Add new constraint x <= 2
model.Add(x <= 2)

# Second optimization
status = solver.Solve(model)
if status == cp_model.OPTIMAL:
    print(f"Second optimization - x: {solver.Value(x)}")