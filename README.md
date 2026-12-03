# Tool library locker simulation (web version)

A discrete event simulation of a self-service tool library, built with SimPy. It runs entirely
in the browser through Pyodide, so you can host it on GitHub Pages without a server.

## Files

| File | What it is |
|---|---|
| `index.html` | The page: sliders, results and charts |
| `sim.py` | The model in Python, loaded by the page |
| `tools.csv` | The list of tools. Edit this to change the tools that appear |
| `simpy-4.1.2-py3-none-any.whl` | The SimPy library, loaded by the page. Don't rename it |

## Put it on GitHub Pages

1. Create a new repository on GitHub, e.g. `tool-library-sim`.
2. Upload all four files to the top level of the repository (**Add file → Upload files**).
3. Go to **Settings → Pages**. Under **Build and deployment**, set **Source** to *Deploy from a branch*,
   then choose the `main` branch and the `/ (root)` folder. Save.
4. After a minute or two the site is live at `https://<your-username>.github.io/tool-library-sim/`.

## Try it on your own computer first

The page has to be served from a web address. Double-clicking `index.html` won't work.
In a terminal, in this folder, run:

```
python -m http.server
```

Then open http://localhost:8000 in your browser.

## Change the tools

Edit `tools.csv`. The columns are:

- `tool_id`: a unique code
- `title`: the tool's name
- `purchase_cost`: the cost of one copy (£)
- `number_of_lockers`: how many copies you stock
- `price_per_use`: the fee per loan (£)
- `requests_per_week`: average requests per week for the tool as a whole, across all copies
- `co2e_saved_per_use_kg`: CO2e saved each time the tool is used (kg)
- `embodied_co2e_kg`: CO2e embodied in making one copy (kg)
- `lifespan_days_of_use`: how many days of use one copy lasts before it needs replacing

The desktop script `tool_library_sim.py` reads the same file. It ignores the carbon and lifespan columns.
