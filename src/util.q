// util.q
// -----------------------------------------------------------------------------
// Small helpers shared across the NYSE TAQ benchmark q scripts.
// Load with: system "l src/util.q"
// runCmd requires the KX OS module to be loaded as `os`.
// -----------------------------------------------------------------------------

// Parse an -idx query filter string into a list of longs. Accepts a single
// value ("42"), a comma-separated list ("32,42,50") or a range ("40-44").
parseIdxFilter: {[s:`C]
  if["," in s; :"J"$"," vs s]; / list
  if["-" in s;                 / range
    (s;e): "J"$"-" vs s;
    :s + til 1 + e - s];
  :enlist "J"$s                / single value
  }

// Runs a program, given as a list of its name and arguments, without a shell.
// Returns the lines it writes to standard output, signals if it fails.
runCmd: {[cmd]
  r: os.proc.start[cmd; ([stdout:`text])];
  if[0 <> r`status; 'first[cmd], " exited with status ", string r`status];
  r`stdout
  }
