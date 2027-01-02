import re


def parse_price(price_raw:str | None) -> tuple[int,int] | None:
    if price_raw == None:
        return None
    pattern = r"₹\s*(\d[\d,]*)(?:\s*[-–—]\s*(\d[\d,]*))?"
    numbers = []

    for low,high in re.findall(pattern, price_raw):
        mini = low.replace(",","")  
        maxi = high.replace(",","")
        
        numbers.append(int(mini))
        if maxi:
            numbers.append(int(maxi))
    if numbers:
        return (min(numbers), max(numbers))
    if "free" in price_raw.lower():
        return (0, 0)
    return None


if __name__ == "__main__":
    print(parse_price("₹,ask"))