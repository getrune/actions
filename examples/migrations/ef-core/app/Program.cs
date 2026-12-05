// An EF Core project with two migrations, for Rune's migrations example. The
// migrations action gives it the database DATABASE_URL names.
using Microsoft.EntityFrameworkCore;

public class Order
{
    public int Id { get; set; }
    public string Customer { get; set; } = "";
    public decimal Total { get; set; }
}

public class ShopContext : DbContext
{
    public DbSet<Order> Orders => Set<Order>();

    protected override void OnConfiguring(DbContextOptionsBuilder options)
    {
        if (!options.IsConfigured)
            options.UseNpgsql(Environment.GetEnvironmentVariable("SHOP_DB") ?? "Host=localhost;Database=shop");
    }
}

public static class Program
{
    public static void Main() { }
}
