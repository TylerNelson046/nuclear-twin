# solvers/ — ODE integration layer. Calls model functions; never contains physics equations.
# All solve_ivp calls use method='Radau', rtol=1e-6, atol=1e-9. sol.success is always checked.
