import graphviz
import os
from django.conf import settings

def generate_prisma_flowchart(project_id, counts, output_format='png'):
    """
    Generates a PRISMA 2020 flowchart based on specific database counts.
    
    Args:
        project_id (int): The database ID for the project, used for filenames.
        counts (dict): Dictionary containing the required counts at each stage.
                      Must include:
                      - 'raw_hits': Initial records identified.
                      - 'duplicates_removed': Duplicates detected.
                      - 'records_screened': Total screened (raw - duplicates).
                      - 'records_excluded': records excluded by title/abstract.
                      - 'fulltext_assessed': records remaining for full-text.
                      - 'fulltext_excluded_total': reports excluded, with reasons.
                      - 'studies_included': The final number.
        output_format (str): 'png' or 'svg'. PNG is easier for PDFs.
    
    Returns:
        str: The full absolute path to the generated image file.
    """
    
    # 1. Initialize the Directed Graph
    dot = graphviz.Digraph('PRISMA_Flowchart', comment='PRISMA 2020 Flowchart')
    
    # 2. Configure Global Styling (Standard Rectangles, uniform font)
    dot.attr('node', shape='box', style='filled', color='black', fillcolor='white', fontname='Arial')
    dot.attr('edge', fontname='Arial', arrowsize='1')
    dot.attr(rankdir='TB')  # Top to Bottom flow
    
    # Helper to format count strings with standardized PRISMA language
    def f_count(text, count):
        return f'{text}\n(n = {count})'

    # 3. Create the Phase Header Nodes (Transparent labels)
    dot.attr('node', shape='plaintext', style='transparent', fontname='Arial Bold')
    header_i = dot.node('Header_I', 'Identification')
    header_s = dot.node('Header_S', 'Screening')
    header_e = dot.node('Header_E', 'Eligibility')
    header_in = dot.node('Header_In', 'Included')
    
    # Revert to standard box nodes for the actual flowchart boxes
    dot.attr('node', shape='box', style='filled', fontname='Arial')

    # ---------------------------------------------------------
    # Phase 1: Identification
    # ---------------------------------------------------------
    records_identified = dot.node('N1', f_count('Records identified through\ndatabase searching', counts['raw_hits']))
    
    # PRISMA often splits identification sources, but for automation, we track 
    # the simple flow from gathered sources to deduction
    duplicates_node = dot.node('Duplicates', f_count('Duplicates removed', counts['duplicates_removed']))

    # ---------------------------------------------------------
    # Phase 2: Screening
    # ---------------------------------------------------------
    # Screened count is calculated: Raw Hits - Duplicates Removed
    calc_screened = counts['raw_hits'] - counts['duplicates_removed']
    records_screened = dot.node('N2', f_count('Records screened', calc_screened))
    
    # This box shows the rejection side-path
    records_excluded = dot.node('Exclude_S', f_count('Records excluded', counts['records_excluded']))

    # ---------------------------------------------------------
    # Phase 3: Eligibility
    # ---------------------------------------------------------
    # This is the full-text assessment box. Count is calculated: Screened - Excluded
    fulltext_assess = dot.node('N3', f_count('Full-text articles assessed\nfor eligibility', counts['fulltext_assessed']))
    
    # This box shows the full-text rejection reasons (CRUCIAL for Review Papers)
    # The counts should ideally break down the reasons (e.g., 'Wrong Outcomes', 'Wrong Population')
    ft_exclude_label = f_count('Full-text articles excluded', counts['fulltext_excluded_total'])
    ft_exclude_label += "\n(Specify reasons dynamically here)" # Replace with formatted string if reasons are tracked
    ft_excluded = dot.node('Exclude_E', ft_exclude_label)

    # ---------------------------------------------------------
    # Phase 4: Included
    # ---------------------------------------------------------
    studies_included = dot.node('N4', f_count('Studies included in\nqualitative synthesis', counts['studies_included']))
    

    # ---------------------------------------------------------
    # Define Connections (Edges)
    # ---------------------------------------------------------
    
    # Direct vertical flow
    dot.edge('N1', 'Duplicates')
    dot.edge('Duplicates', 'N2')
    dot.edge('N2', 'N3')
    dot.edge('N3', 'N4')
    
    # Rejection side-paths (constraint='false' forces horizontal alignment)
    dot.edge('N2', 'Exclude_S', style='dashed')
    dot.edge('N3', 'Exclude_E', style='dashed')
    
    # (Optional) Enforce Left-to-Right layout of headers vs. boxes using rank constraint
    with dot.subgraph(name='cluster_layout') as s:
        s.attr(style='invis') # Subgraph is invisible
        # Force Header_I to be at the same vertical level as N1
        s.attr(rank='same')
        s.node('Header_I')
        s.node('N1')

    # ---------------------------------------------------------
    # Render and Save the Image
    # ---------------------------------------------------------
    output_filename = f'prisma_flowchart_proj_{project_id}'
    
    # Define a location within your Django settings.MEDIA_ROOT
    relative_path = os.path.join('project_figures', output_filename)
    absolute_output_path = os.path.join(settings.MEDIA_ROOT, relative_path)

    # Ensure directory exists
    os.makedirs(os.path.dirname(absolute_output_path), exist_ok=True)
    
    # 'cleanup=True' removes the temporary graphviz source (.gv) file after rendering
    rendered_path = dot.render(absolute_output_path, format=output_format, cleanup=True)
    
    # Returns absolute path for Celery/Backend processes to move to final location
    return rendered_path
